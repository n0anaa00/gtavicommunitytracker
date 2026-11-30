import time
import json
import logging
import os
from datetime import datetime

import paho.mqtt.client as mqtt
from kuksa_client.grpc import VSSClient, Datapoint

# --------------------------------------------------
# Configuration
# --------------------------------------------------

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TOPIC = "gta6/community/#"

KUKSA_HOST = os.getenv("KUKSA_HOST", "kuksa")
KUKSA_PORT = int(os.getenv("KUKSA_PORT", "55555"))

# MQTT topic -> Kuksa VSS signal
SIGNAL_MAP = {
    "gta6/community/wikimedia/pageviews":
        "Vehicle.GTA6.Community.Wikimedia.Pageviews",

    "gta6/community/youtube/video_views":
        "Vehicle.GTA6.Community.YouTube.VideoViews",

    "gta6/community/youtube/video_likes":
        "Vehicle.GTA6.Community.YouTube.VideoLikes",

    "gta6/community/youtube/live_concurrent_viewers":
        "Vehicle.GTA6.Community.YouTube.LiveConcurrentViewers",
}


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

logger = logging.getLogger("mqtt-to-kuksa")


# --------------------------------------------------
# Kuksa connection
# --------------------------------------------------

kuksa = VSSClient(KUKSA_HOST, KUKSA_PORT)


def connect_to_kuksa():
    """Connect to Kuksa, retrying if it is not ready yet."""

    while True:
        try:
            logger.info(
                "Connecting to Kuksa at %s:%s...",
                KUKSA_HOST,
                KUKSA_PORT
            )

            kuksa.connect()

            logger.info("Connected to Kuksa Databroker.")
            return

        except Exception as error:
            logger.error("Kuksa connection failed: %s", error)

            try:
                kuksa.disconnect()
            except Exception:
                pass

            time.sleep(5)


# --------------------------------------------------
# Observation handling
# --------------------------------------------------

# Tracks the newest timestamp published for each signal.
latest_timestamps = {}


def parse_timestamp(value):
    """Convert an ISO timestamp into a comparable datetime."""

    if not value:
        raise ValueError("Observation is missing observed_at")

    timestamp = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    return timestamp


def process_message(topic, payload):
    """Convert an MQTT observation into a Kuksa VSS update."""

    # 1. Map MQTT topic to VSS signal
    signal = SIGNAL_MAP.get(topic)

    if signal is None:
        logger.warning("Ignoring unmapped topic: %s", topic)
        return

    # 2. Decode JSON
    observation = json.loads(payload.decode("utf-8"))

    # 3. Extract metric value
    value = observation.get("value")

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid observation value: {value}")

    if value < 0:
        raise ValueError(f"Negative observation value: {value}")

    # 4. Kuksa VSS signals are defined as Uint64
    value = int(value)

    # 5. Validate observation timestamp
    timestamp = parse_timestamp(observation.get("observed_at"))

    # 6. Prevent an older observation from overwriting newer data
    previous_timestamp = latest_timestamps.get(signal)

    if previous_timestamp and timestamp < previous_timestamp:
        logger.info(
            "Ignoring older observation for %s (%s)",
            signal,
            timestamp.isoformat()
        )
        return

    # 7. Publish to Kuksa
    kuksa.set_current_values({
        signal: Datapoint(value)
    })

    latest_timestamps[signal] = timestamp

    logger.info(
        "Kuksa updated: %s = %s | observed_at=%s",
        signal,
        value,
        timestamp.isoformat()
    )


# --------------------------------------------------
# MQTT callbacks
# --------------------------------------------------

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        logger.info("Connected to MQTT broker.")
        client.subscribe(MQTT_TOPIC, qos=1)
        logger.info("Subscribed to %s", MQTT_TOPIC)
    else:
        logger.error("MQTT connection failed: %s", reason_code)


def on_message(client, userdata, message):
    try:
        process_message(
            message.topic,
            message.payload
        )

    except Exception as error:
        logger.error(
            "Failed to process MQTT message on %s: %s",
            message.topic,
            error
        )


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():
    connect_to_kuksa()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="gta6-mqtt-to-kuksa"
    )

    client.on_connect = on_connect
    client.on_message = on_message

    logger.info(
        "Connecting to MQTT broker at %s:%s...",
        MQTT_HOST,
        MQTT_PORT
    )

    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)

    try:
        client.loop_forever()

    finally:
        client.disconnect()
        kuksa.disconnect()


if __name__ == "__main__":
    main()