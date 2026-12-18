# Copyright 2026 sinapah
# See LICENSE file for licensing details.
#
# The integration tests use the Jubilant library and the pytest-jubilant plugin.
# See https://canonical.com/juju/docs/ops/latest/howto/write-integration-tests-for-a-charm/
#
# pytest-jubilant provides a module-scoped `juju` fixture that creates a temporary Juju model.
# The `charm` fixture is defined in conftest.py.

import logging
import pathlib

import jubilant
import pytest
import yaml

logger = logging.getLogger(__name__)

METADATA = yaml.safe_load(pathlib.Path("charmcraft.yaml").read_text())


@pytest.mark.juju_setup
def test_deploy(charm: pathlib.Path, juju: jubilant.Juju):
    """Deploy telemetrygen and an OTLP collector, relate them and wait for active."""
    image = METADATA["resources"]["telemetrygen-image"]["upstream-source"]
    resources = {"telemetrygen-image": image}
    juju.deploy(charm, app="telemetrygen", resources=resources, trust=True)
    juju.deploy("opentelemetry-collector-k8s", app="otelcol", channel="dev/edge", trust=True)
    juju.integrate("telemetrygen:send-otlp", "otelcol:receive-otlp")
    # Otelcol won't be active without having backends to send to.
    juju.wait(
        lambda status: jubilant.all_active(status, "telemetrygen"),
        timeout=1200,
    )


def test_generates_telemetry(juju: jubilant.Juju):
    """Check that the telemetrygen services are running and report the endpoint."""
    status = juju.status()
    unit = status.apps["telemetrygen"].units["telemetrygen/0"]
    assert unit.workload_status.current == "active"
    assert "sending traces, metrics, logs" in unit.workload_status.message
