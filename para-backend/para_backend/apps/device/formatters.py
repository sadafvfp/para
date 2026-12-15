from .exceptions import UnsupportedMunicipalityDevice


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
        formatter_cls = cls.registry.get(device_type)
        if formatter_cls is None:
            raise UnsupportedMunicipalityDevice(
                f"No municipality formatter registered for device type '{device_type}'."
            )
        return formatter_cls()


@MunicipalityFormatter.register("SAPA")
class SAPAFormatter:
    def format(self, payload):
        return {
            "name": payload.get("device_id"),
            "pm10": payload.get("pm10"),
            "pm25": payload.get("pm25"),
            "o3": payload.get("o3"),
            "co": payload.get("co"),
            "no2": payload.get("no2"),
            "so2": payload.get("so2"),
            "temperature": payload.get("temperature"),
            "humidity": payload.get("humidity"),
        }


@MunicipalityFormatter.register("OSPM")
class OSPMFormatter:
    def format(self, payload):
        return {
            "name": payload.get("device_id"),
            "pm10": payload.get("pm10"),
            "pm25": payload.get("pm25"),
            "temperature": payload.get("temperature"),
            "humidity": payload.get("humidity"),
        }


@MunicipalityFormatter.register("ESPS")
class ESPSFormatter:
    def format(self, payload):
        return {
            "name": payload.get("device_id"),
            "pm10": payload.get("pm10"),
            "pm25": payload.get("pm25"),
            "temperature": payload.get("temperature"),
            "humidity": payload.get("humidity"),
        }


@MunicipalityFormatter.register("OSPL")
class OSPLFormatter:
    def format(self, payload):
        return {
            "name": payload.get("device_id"),
            "pm10": payload.get("leq"),
            "no2": payload.get("pressure"),
            "temp": payload.get("temperature"),
            "hum": payload.get("humidity"),
        }
