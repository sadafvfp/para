import paho.mqtt.publish as publish

# MQTT Configuration
MQTT_BROKER = '5.152.44.115'  # Your MQTT broker address
MQTT_PORT = 1883           # Default MQTT port
MQTT_USERNAME = 'admin'    # Your MQTT username
MQTT_PASSWORD = 'gpNooHtkVQP2I7AD53dw'  # Your MQTT password
TOPIC = 'sensors/OSPM'     # The topic to publish to

# Payload data
payload = {
    "device": "OSPM",
    "device_id": "1000",
    "temperature": 25.0,
    "pm25": 12.5,
    "pm10": 10.0,
    "o3": 15.3,
    "no2": 20.5,
    "so2": 5.4,
    "co": 0.7,
    "humidity": 45.0
}
publish.single(
    TOPIC,
    payload=payload,
    hostname=MQTT_BROKER,
    port=MQTT_PORT,
    auth={'username': MQTT_USERNAME, 'password': MQTT_PASSWORD},
)
print("Message sent!")