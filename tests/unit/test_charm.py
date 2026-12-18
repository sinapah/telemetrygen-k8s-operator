# Copyright 2026 sinapah
# See LICENSE file for licensing details.

import json

import ops
import pytest
from ops import testing

from charm import BINARY, DURATION, TelemetrygenK8SCharm

GRPC_ENDPOINT = {
    "protocol": "grpc",
    "endpoint": "otelcol.test.svc.cluster.local:4317",
    "telemetries": ["logs", "metrics", "traces"],
    "insecure": True,
}


def otlp_relation(endpoints: list[dict] | None = None) -> testing.Relation:
    payload = {"endpoints": endpoints if endpoints is not None else [GRPC_ENDPOINT]}
    return testing.Relation(
        "send-otlp",
        remote_app_data={"endpoints": json.dumps(payload["endpoints"])},
    )


def container() -> testing.Container:
    return testing.Container("telemetrygen", can_connect=True)


def run(relations=(), config=None, containers=None):
    ctx = testing.Context(TelemetrygenK8SCharm)
    state = testing.State(
        leader=True,
        containers=containers if containers is not None else {container()},
        relations=set(relations),
        config=config or {},
    )
    return ctx.run(ctx.on.config_changed(), state)


def service_command(state: testing.State, signal: str) -> str:
    plan = state.get_container("telemetrygen").plan
    return plan.services[signal].command


def test_blocked_without_relation():
    state = run()

    assert state.unit_status == ops.BlockedStatus("missing send-otlp relation")


def test_waiting_when_relation_has_no_grpc_endpoint():
    relation = otlp_relation(endpoints=[{**GRPC_ENDPOINT, "protocol": "http"}])

    state = run(relations=[relation])

    assert state.unit_status == ops.WaitingStatus("waiting for OTLP endpoint on send-otlp")


def test_starts_all_signals_with_endpoint_and_rates():
    state = run(
        relations=[otlp_relation()],
        config={"traces-rate": 5, "metrics-rate": 3, "logs-rate": 2},
    )

    assert state.unit_status == ops.ActiveStatus(
        f"sending traces, metrics, logs to {GRPC_ENDPOINT['endpoint']}"
    )
    assert service_command(state, "traces") == (
        f"{BINARY} traces --otlp-endpoint {GRPC_ENDPOINT['endpoint']} "
        f"--duration {DURATION} --rate 5 --otlp-insecure"
    )
    assert service_command(state, "metrics").endswith("--rate 3 --otlp-insecure")
    assert service_command(state, "logs").endswith("--rate 2 --otlp-insecure")


def test_zero_rate_disables_signal():
    state = run(relations=[otlp_relation()], config={"metrics-rate": 0})

    assert state.unit_status == ops.ActiveStatus(
        f"sending traces, logs to {GRPC_ENDPOINT['endpoint']}"
    )
    assert state.get_container("telemetrygen").service_statuses.get("metrics") is None
    assert state.get_container("telemetrygen").service_statuses.get("traces") == (
        ops.pebble.ServiceStatus.ACTIVE
    )


def test_all_rates_zero_is_blocked():
    state = run(
        relations=[otlp_relation()],
        config={"traces-rate": 0, "metrics-rate": 0, "logs-rate": 0},
    )

    assert state.unit_status == ops.BlockedStatus("all signal rates are 0")


def test_negative_rate_is_blocked():
    state = run(relations=[otlp_relation()], config={"logs-rate": -1})

    assert state.unit_status == ops.BlockedStatus("signal rates must be >= 0")


def test_disabling_running_signal_stops_its_service():
    ctx = testing.Context(TelemetrygenK8SCharm)
    running = testing.Container(
        "telemetrygen",
        can_connect=True,
        service_statuses={"traces": ops.pebble.ServiceStatus.ACTIVE},
    )
    state = testing.State(
        leader=True,
        containers={running},
        relations={otlp_relation()},
        config={"traces-rate": 0},
    )

    state = ctx.run(ctx.on.config_changed(), state)

    assert state.get_container("telemetrygen").service_statuses.get("traces") != (
        ops.pebble.ServiceStatus.ACTIVE
    )


def test_insecure_flag_follows_endpoint():
    secure = {**GRPC_ENDPOINT, "insecure": False}

    state = run(relations=[otlp_relation(endpoints=[secure])])

    assert "--otlp-insecure" not in service_command(state, "traces")


def test_waits_for_container():
    state = run(containers={testing.Container("telemetrygen", can_connect=False)})

    assert state.unit_status == ops.WaitingStatus("waiting for telemetrygen container")


@pytest.mark.parametrize("signal", ["traces", "metrics", "logs"])
def test_service_per_signal_overrides_rock_entrypoint(signal):
    state = run(relations=[otlp_relation()])

    service = state.get_container("telemetrygen").plan.services[signal]
    assert service.override == "replace"
    assert service.command.startswith(f"{BINARY} {signal} ")
