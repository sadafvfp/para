import paho.mqtt.client as mqtt
import json
from datetime import datetime
from django.db.utils import OperationalError
from django.db import connections  


# MQTT Configuration
MQTT_BROKER = '5.182.44.115'  # Replace with your RabbitMQ broker's address
MQTT_PORT = 1883
MQTT_USERNAME = 'admin'
MQTT_PASSWORD = 'gpNooHtkVQP2I7AD53dw'
TOPIC = 'sensors/OSPM'  # Adjust the topic as per your setup

# Callback when the client connects to the broker
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Connected successfully to RabbitMQ MQTT broker")
        client.subscribe(TOPIC)  # Subscribe to all topics under 'sensors/'
    else:
        print(f"Connection failed with code {rc}")
        
def save_to_database(data):
    sql_query = """
    INSERT INTO device_test (device, device_id, created_datetime, pm25, pm10, temperature, o3, no2, so2, co, humidity)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """
    params = [
        data.get("device", None),
        data.get("device_id", None),
        datetime.now(),
        data.get("pm25", None),
        data.get("pm10", None),
        data.get("temperature", None),
        data.get("o3", None),
        data.get("no2", None),
        data.get("so2", None),
        data.get("co", None),
        data.get("humidity", None),
    ]
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute(sql_query, params)
        print("Data saved successfully!")
    except OperationalError as e:
        print(f"Database error: {str(e)}")
    except Exception as e:
        print(f"Unexpected error: {str(e)}")
        
# Callback when a message is received
def on_message(client, userdata, msg):
    try:
        print(f"Received message: {msg.payload.decode()} on topic: {msg.topic}")
        data = json.loads(msg.payload.decode())  # Parse JSON data from the MQTT message
        save_to_database(data)  # Save to your database
    except json.JSONDecodeError as e:
        print(f"Error decoding JSON: {e}")
    except Exception as e:
        print(f"Error processing message: {e}")

# MQTT Client Setup
client = mqtt.Client()
client.connect(MQTT_BROKER, MQTT_PORT, 60)
client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)  # Set username and password
client.on_connect = on_connect
client.on_message = on_message

# Connect to the broker and start the loop

client.loop_forever()
