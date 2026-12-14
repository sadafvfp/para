class MunicipalityFormatter:
    registry = {}

    @classmethod
    def register(cls, device_type):
        def wrapper(formatter_cls):
            cls.registry[device_type] = formatter_cls
            return formatter_cls

        return wrapper

    @classmethod
    def get(cls, device_type):
        return cls.registry[device_type]()


@MunicipalityFormatter.register("SAPA")
class SAPAFormatter:
    def format(self, payload):
        return {
            "name": payload["device_id"],
            "pm10": payload["pm10"],
            "pm25": payload["pm25"],
            "o3": payload["o3"],
            "co": payload["co"],
            "no2": payload["no2"],
            "so2": payload["so2"],
            "temperature": payload["temperature"],
            "humidity": payload["humidity"],
        }


@MunicipalityFormatter.register("OSPL")
class OSPLFormatter:
    def format(self, payload):
        return {
            "name": payload["device_id"],
            "pm10": payload["leq"],
            "no2": payload["pressure"],
            "temp": payload["temperature"],
            "hum": payload["humidity"],
        }
