#!/usr/bin/env python3
# Copyright 2026 sinapah
# See LICENSE file for licensing details.

"""Charm the OpenTelemetry telemetrygen load generator."""

import logging
import shlex

import ops
from charmlibs.interfaces.otlp import OtlpEndpoint, OtlpRequirer

logger = logging.getLogger(__name__)

CONTAINER_NAME = "telemetrygen"
RELATION_NAME = "send-otlp"
LAYER_NAME = "telemetrygen"
BINARY = "/usr/bin/telemetrygen"
DURATION = "87600h"
SIGNALS = ("traces", "metrics", "logs")


class TelemetrygenK8SCharm(ops.CharmBase):
    """Charm the telemetrygen workload."""

    def __init__(self, framework: ops.Framework):
        super().__init__(framework)
        self.container = self.unit.get_container(CONTAINER_NAME)
        self.otlp = OtlpRequirer(
            self,
            relation_name=RELATION_NAME,
            protocols=["grpc"],
            telemetries=list(SIGNALS),
        )

        for event in (
            self.on[CONTAINER_NAME].pebble_ready,
            self.on.config_changed,
            self.on[RELATION_NAME].relation_changed,
            self.on[RELATION_NAME].relation_broken,
        ):
            framework.observe(event, self._reconcile)

    def _reconcile(self, _: ops.EventBase) -> None:
        """Converge the Pebble services and unit status on the current state."""
        if not self.container.can_connect():
            self.unit.status = ops.WaitingStatus("waiting for telemetrygen container")
            return

        rates = {signal: int(self.config[f"{signal}-rate"]) for signal in SIGNALS}
        endpoint = self._endpoint()
        running = {signal for signal, rate in rates.items() if endpoint is not None and rate > 0}

        self.container.add_layer(LAYER_NAME, _build_layer(endpoint, rates, running), combine=True)
        self.container.replan()
        self._stop_inactive(running)
        self.unit.status = self._status(endpoint, rates, running)

    def _endpoint(self) -> OtlpEndpoint | None:
        """Return the gRPC OTLP endpoint published on the relation, if any."""
        endpoints = self.otlp.endpoints
        if not endpoints:
            return None
        return next(iter(endpoints.values()))

    def _stop_inactive(self, running: set[str]) -> None:
        """Stop signal services that are not supposed to run."""
        for name, info in self.container.get_services(*SIGNALS).items():
            if name not in running and info.is_running():
                self.container.stop(name)

    def _status(
        self, endpoint: OtlpEndpoint | None, rates: dict[str, int], running: set[str]
    ) -> ops.StatusBase:
        """Return the unit status describing the reconciled state."""
        if any(rate < 0 for rate in rates.values()):
            return ops.BlockedStatus("signal rates must be >= 0")
        if not self.model.relations[RELATION_NAME]:
            return ops.BlockedStatus(f"missing {RELATION_NAME} relation")
        if endpoint is None:
            return ops.WaitingStatus(f"waiting for OTLP endpoint on {RELATION_NAME}")
        if not running:
            return ops.BlockedStatus("all signal rates are 0")
        signals = ", ".join(signal for signal in SIGNALS if signal in running)
        return ops.ActiveStatus(f"sending {signals} to {endpoint.endpoint}")


def _command(signal: str, endpoint: OtlpEndpoint | None, rate: int) -> str:
    """Return the telemetrygen command line for a signal."""
    args = [BINARY, signal]
    if endpoint is None:
        return shlex.join(args)
    args += ["--otlp-endpoint", endpoint.endpoint, "--duration", DURATION, "--rate", str(rate)]
    if endpoint.insecure:
        args.append("--otlp-insecure")
    return shlex.join(args)


def _build_layer(
    endpoint: OtlpEndpoint | None, rates: dict[str, int], running: set[str]
) -> ops.pebble.Layer:
    """Build the Pebble layer with one service per signal."""
    services: dict[str, ops.pebble.ServiceDict] = {
        signal: {
            "override": "replace",
            "summary": f"telemetrygen {signal}",
            "command": _command(signal, endpoint, rates[signal]),
            "startup": "enabled" if signal in running else "disabled",
            "on-success": "restart",
            "on-failure": "restart",
        }
        for signal in SIGNALS
    }
    return ops.pebble.Layer({"services": services})


if __name__ == "__main__":  # pragma: nocover
    ops.main(TelemetrygenK8SCharm)
