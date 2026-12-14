class AQICalculator:
    """
    EPA AQI calculator.

    Expected input units:
        PM2.5: µg/m³
        PM10 : µg/m³
        CO   : ppb
        NO2  : ppb
        SO2  : ppb
        O3   : ppb

    Note:
        The input value must already represent the required averaging
        period for the pollutant.
    """

    BREAKPOINTS = {
        "PM25": [
            (0.0, 12.0, 0, 50),
            (12.1, 35.4, 51, 100),
            (35.5, 55.4, 101, 150),
            (55.5, 150.4, 151, 200),
            (150.5, 250.4, 201, 300),
            (250.5, 350.4, 301, 400),
            (350.5, 500.4, 401, 500),
        ],
        "PM10": [
            (0, 54, 0, 50),
            (55, 154, 51, 100),
            (155, 254, 101, 150),
            (255, 354, 151, 200),
            (355, 424, 201, 300),
            (425, 604, 301, 500),
        ],
        "NO2": [
            (0, 53, 0, 50),
            (54, 100, 51, 100),
            (101, 360, 101, 150),
            (361, 649, 151, 200),
            (650, 1249, 201, 300),
            (1250, 1649, 301, 400),
            (1650, 2049, 401, 500),
        ],
        "SO2_1h": [
            (0, 35, 0, 50),
            (36, 75, 51, 100),
            (76, 185, 101, 150),
            (186, 304, 151, 200),
        ],
        "SO2_24h": [
            (305, 604, 201, 300),
            (605, 804, 301, 400),
            (805, 1004, 401, 500),
        ],
        # "SO2": [
        #     (0, 35, 0, 50),
        #     (36, 75, 51, 100),
        #     (76, 185, 101, 150),
        #     (186, 304, 151, 200),
        #     (305, 604, 201, 300),
        #     (605, 804, 301, 400),
        #     (805, 1004, 401, 500),
        # ],
        "CO": [
            (0.0, 4.4, 0, 50),
            (4.5, 9.4, 51, 100),
            (9.5, 12.4, 101, 150),
            (12.5, 15.4, 151, 200),
            (15.5, 30.4, 201, 300),
            (30.5, 50.4, 301, 500),
        ],
        "O3_8h": [
            (0, 54, 0, 50),
            (55, 70, 51, 100),
            (71, 85, 101, 150),
            (86, 105, 151, 200),
            (106, 200, 201, 300),
        ],
        "O3_1h": [
            (125, 164, 101, 150),
            (165, 204, 151, 200),
            (205, 404, 201, 300),
            (405, 504, 301, 400),
            (505, 604, 401, 500),
        ],
    }

    @classmethod
    def _calculate(cls, value, pollutant):
        """Calculate AQI using the pollutant's breakpoint table."""

        if value is None:
            return None

        if value < 0:
            return 0

        for c_low, c_high, i_low, i_high in cls.BREAKPOINTS[pollutant]:
            if c_low <= value <= c_high:
                aqi = (i_high - i_low) / (c_high - c_low) * (value - c_low) + i_low

                return round(aqi)

        # Value is above the highest breakpoint.
        return 500

    @classmethod
    def PM25(cls, value):
        """
        PM2.5 input: µg/m³
        Truncate to 1 decimal place.
        """
        value = int(value * 10) / 10
        return cls._calculate(value, "PM25")

    @classmethod
    def PM10(cls, value):
        """
        PM10 input: µg/m³
        Truncate to integer.
        """
        value = int(value)
        return cls._calculate(value, "PM10")

    @classmethod
    def NO2(cls, value):
        """
        NO2 input: ppb
        Truncate to integer.
        """
        value = int(value)
        return cls._calculate(value, "NO2")

    @classmethod
    def SO2(cls, value_1h=None, value_24h=None):
        """
        SO2 input: ppb (truncated to integer)

        - 1-hour < 304 ppb: AQI from the 1-hour table (max 199).
        - 1-hour >= 304 ppb (AQI >= 200): AQI is calculated from the
        24-hour concentration.
        - If the 24-hour value is missing or below 305 ppb (no AQI defined
        there), fall back to 200.
        - 24-hour values above 1004 ppb are calculated uncapped (AQI > 500).
        """
        if value_1h is None:
            return None

        v1 = int(value_1h)

        if v1 < 304:
            return cls._calculate(v1, "SO2_1h", allow_above_500=False)

        if value_24h is None:
            return 200

        v24 = int(value_24h)
        aqi = cls._calculate(v24, "SO2_24h")

        return aqi if aqi is not None else 200

    @classmethod
    def CO(cls, value):
        """
        CO input: ppb
        Convert ppb → ppm.
        """
        value = value / 1000
        return cls._calculate(value, "CO")

    @classmethod
    def O3(cls, value_8h=None, value_1h=None):
        """
        O3 input: ppb (truncated to integer)

        - 8-hour value defines AQI up to 300 only (max 200 ppb).
        - AQI >= 301 is calculated from the 1-hour concentration (>= 405 ppb).
        - 1-hour value is only used when it is >= 125 ppb (below that the
        1-hour table does not define an AQI).
        - If both apply, the higher AQI is returned.
        - 1-hour values above 604 ppb are calculated uncapped (AQI > 500).
        """
        candidates = []

        if value_8h is not None:
            v8 = int(value_8h)
            if v8 <= 200:
                candidates.append(cls._calculate(v8, "O3_8h", allow_above_500=False))
            # else:
            #     candidates.append(
            #         300
            #     )  # 8-hr maxes out at 300; 1-hr decides beyond that

        if value_1h is not None:

            v1 = int(value_1h)
            if v1 >= 125:
                candidates.append(cls._calculate(v1, "O3_1h"))

        candidates = [c for c in candidates if c is not None]
        return max(candidates) if candidates else None
