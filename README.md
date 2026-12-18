# telemetrygen-k8s-operator

Juju Kubernetes charm for [telemetrygen](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/cmd/telemetrygen), the OpenTelemetry synthetic telemetry generator. It runs one Pebble service per signal (`traces`, `metrics`, `logs`) and sends the generated data to an OTLP endpoint over gRPC.

The workload image is `ghcr.io/sinapah/telemetrygen-rock/telemetrygen:0.167.0-26.04_edge`, built from the `telemetrygen-rock` repository.

## Relations

`send-otlp` (interface `otlp`, requires): relate to the `receive-otlp` endpoint of `opentelemetry-collector-k8s`. Only gRPC endpoints are used. The first endpoint published on the relation is used.

## Configuration

- `traces-rate`, `metrics-rate`, `logs-rate` (int, default `1`): passed to `telemetrygen <signal> --rate`. Set to `0` to disable that signal. Negative values block the unit.

Each running service is started with `--duration 87600h`, so it keeps generating data for the lifetime of the deployment.

## Status

- `waiting for telemetrygen container`: the workload container is not reachable yet.
- `missing send-otlp relation`: no relation is integrated.
- `waiting for OTLP endpoint on send-otlp`: the relation exists but has no endpoint yet.
- `all signal rates are 0`: the relation exists but every rate is `0`.
- `signal rates must be >= 0`: a rate is negative.
- `sending <signals> to <endpoint>`: active.

## Deploying

    juju deploy telemetrygen-k8s --trust
    juju deploy opentelemetry-collector-k8s --channel dev/edge --trust
    juju integrate telemetrygen-k8s:send-otlp opentelemetry-collector-k8s:receive-otlp
