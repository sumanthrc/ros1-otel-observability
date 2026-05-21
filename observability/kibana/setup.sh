#!/bin/sh
# Provisions Kibana data views and saved searches for ROS 1 OTel observability.
# Runs once via the kibana-setup docker-compose service after Kibana is healthy.
set -e

KIBANA_URL="${KIBANA_URL:-http://kibana:5601}"

echo "[kibana-setup] Creating data view: otel-logs (OpenTelemetry Logs)"
curl -sf -X POST "${KIBANA_URL}/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "id": "otel-logs",
      "title": "otel-logs*",
      "name": "OpenTelemetry Logs",
      "timeFieldName": "@timestamp"
    }
  }' && echo " ok" || echo " (may already exist, continuing)"

echo "[kibana-setup] Creating data view: jaeger-spans (Jaeger Trace Spans)"
curl -sf -X POST "${KIBANA_URL}/api/data_views/data_view" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "data_view": {
      "id": "jaeger-spans",
      "title": "jaeger-span-*",
      "name": "Jaeger Spans",
      "timeFieldName": "startTimeMillis"
    }
  }' && echo " ok" || echo " (may already exist, continuing)"

echo "[kibana-setup] Creating saved search: ROS 1 OTel Logs"
curl -sf -X POST "${KIBANA_URL}/api/saved_objects/search/ros1-otel-logs?overwrite=true" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "attributes": {
      "title": "ROS 1 OTel Logs",
      "description": "All ROS 1 OpenTelemetry logs. Open in Discover to explore by service, trace ID, or log level.",
      "columns": ["service.name", "log.level", "message", "trace.id", "span.id"],
      "sort": [["@timestamp", "desc"]],
      "kibanaSavedObjectMeta": {
        "searchSourceJSON": "{\"index\":\"otel-logs\",\"query\":{\"query\":\"service.namespace: \\\"ros1-otel\\\"\",\"language\":\"lucene\"},\"filter\":[]}"
      }
    },
    "references": [
      {"id": "otel-logs", "name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern"}
    ]
  }' && echo " ok"

echo "[kibana-setup] Creating saved search: ROS 1 gpio_node Pipeline Logs"
curl -sf -X POST "${KIBANA_URL}/api/saved_objects/search/ros1-gpio-pipeline-logs?overwrite=true" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "attributes": {
      "title": "ROS 1 gpio_node Pipeline Logs",
      "description": "Logs from the live gpio_node pipeline. Filter by trace.id to correlate with Jaeger traces.",
      "columns": ["@timestamp", "service.name", "log.level", "message", "trace.id", "span.id"],
      "sort": [["@timestamp", "desc"]],
      "kibanaSavedObjectMeta": {
        "searchSourceJSON": "{\"index\":\"otel-logs\",\"query\":{\"query\":\"service.name: (\\\"gpio_node\\\" OR \\\"charge_control\\\" OR \\\"grpc_client\\\" OR \\\"grpc_stub_server\\\" OR \\\"health_monitor\\\" OR \\\"monitoring_aggregator\\\")\",\"language\":\"lucene\"},\"filter\":[]}"
      }
    },
    "references": [
      {"id": "otel-logs", "name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern"}
    ]
  }' && echo " ok"

echo "[kibana-setup] Creating saved search: ROS 1 Error Logs"
curl -sf -X POST "${KIBANA_URL}/api/saved_objects/search/ros1-error-logs?overwrite=true" \
  -H "Content-Type: application/json" \
  -H "kbn-xsrf: true" \
  -d '{
    "attributes": {
      "title": "ROS 1 Error Logs",
      "description": "ERROR and WARN level logs across all ROS 1 OTel services.",
      "columns": ["@timestamp", "service.name", "log.level", "message", "trace.id"],
      "sort": [["@timestamp", "desc"]],
      "kibanaSavedObjectMeta": {
        "searchSourceJSON": "{\"index\":\"otel-logs\",\"query\":{\"query\":\"service.namespace: \\\"ros1-otel\\\" AND log.level: (ERROR OR WARN)\",\"language\":\"lucene\"},\"filter\":[]}"
      }
    },
    "references": [
      {"id": "otel-logs", "name": "kibanaSavedObjectMeta.searchSourceJSON.index", "type": "index-pattern"}
    ]
  }' && echo " ok"

echo "[kibana-setup] Done. Open Kibana at http://localhost:5601"
echo "  Analytics > Discover > Open saved search to explore logs"
