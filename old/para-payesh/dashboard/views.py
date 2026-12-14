from django.http import JsonResponse
from django.db import DatabaseError, connection
from django.shortcuts import render
from django.utils.dateparse import parse_datetime
from django.contrib.auth.decorators import login_required

from payesh.models import Device_ESPS, DeviceInfo, Device_SAPA, Device_OSPM

MODEL_CHOICES = {
    "SAPA": {
        "3m": Device_SAPA,
        "hourly": Device_SAPA,
        "daily": Device_SAPA,
        "parameters": [
            "pm10",
            "pm25",
            "so2",
            "no2",
            "o3",
            "co",
            "temperature",
            "humidity",
        ],
    },
    "OSPM": {
        "3m": Device_OSPM,
        "hourly": Device_OSPM,
        "daily": Device_OSPM,
        "parameters": ["pm10", "pm25", "temperature", "humidity"],
    },
    "ESPS": {
        "3m": Device_ESPS,
        "hourly": Device_ESPS,
        "daily": Device_ESPS,
        "parameters": ["pm10", "pm25", "temperature", "humidity"],
    },
}

PARAMETER_LABELS = {
    "pm10": "PM10",
    "pm25": "PM2.5",
    "so2": "SO2",
    "no2": "NO2",
    "o3": "O3",
    "co": "CO",
    "temperature": "Temperature",
    "humidity": "Humidity",
}

GRANULARITIES = {
    "3m": "Three minutes",
    "hourly": "Hourly",
    "daily": "Daily",
}

CHART_X_POINT_WIDTH = 35
CHART_Y_DATASET_HEIGHT = 130

PARAMETER_COLUMNS = {
    "3m": {
        "pm10": "pm10",
        "pm25": "pm25",
        "so2": "so2",
        "no2": "no2",
        "o3": "o3",
        "co": "co",
        "temperature": "temperature",
        "humidity": "humidity",
    },
    "hourly": {
        "pm10": "pm10_avg",
        "pm25": "pm25_avg",
        "so2": "so2_avg",
        "no2": "no2_avg",
        "o3": "o3_avg",
        "co": "co_avg",
        "temperature": "temperature_avg",
        "humidity": "humidity_avg",
    },
    "daily": {
        "pm10": "pm10_daily",
        "pm25": "pm25_daily",
    },
}

@login_required
def dashboard(request):
    return render(
        request,
        "dashboard/index.html",
        {
            "granularities": GRANULARITIES,
            "parameters": PARAMETER_LABELS,
            "chart_x_point_width": CHART_X_POINT_WIDTH,
            "chart_y_dataset_height": CHART_Y_DATASET_HEIGHT,
        },
    )

@login_required
def devices(request):
    infos = (
        DeviceInfo.objects.filter(device__in=MODEL_CHOICES.keys())
        .order_by("device", "device_id")
        .values(
            "device",
            "device_id",
            "province",
            "city",
            "stationName",
        )
    )

    devices_by_type = {device_type: [] for device_type in MODEL_CHOICES}

    for info in infos:
        label_parts = [
            info["device"],
            str(info["device_id"]),
            info["province"],
            info["city"],
            info["stationName"],
        ]
        label = " - ".join(str(part) for part in label_parts if part)
        device_type = info["device"]

        devices_by_type[device_type].append(
            {
                "id": f"{device_type}:{info['device_id']}",
                "device_id": info["device_id"],
                "device_type": device_type,
                "name": label,
                # "status_flag": info["status_flag"],
                "parameters": MODEL_CHOICES[device_type]["parameters"],
            }
        )

    return JsonResponse(
        {
            "devices": devices_by_type,
            "parameters": PARAMETER_LABELS,
            "granularities": GRANULARITIES,
        }
    )

@login_required
def chart_data(request):
    device_values = request.GET.getlist("devices")
    parameters = request.GET.getlist("parameters")
    granularity = request.GET.get("granularity", "3m")
    start_date = parse_datetime(request.GET.get("start_date", ""))
    end_date = parse_datetime(request.GET.get("end_date", ""))

    if not device_values:
        return JsonResponse({"error": "Select at least one device."}, status=400)
    if granularity not in GRANULARITIES:
        return JsonResponse({"error": "Invalid granularity."}, status=400)
    if not start_date or not end_date or start_date >= end_date:
        return JsonResponse({"error": "Select a valid start and end date."}, status=400)

    series = []
    labels = []

    for device_value in device_values:
        try:
            device_type, device_id = device_value.split(":", 1)
            device_id = int(device_id)
        except ValueError:
            return JsonResponse({"error": "Invalid device info value."}, status=400)

        if device_type not in MODEL_CHOICES:
            return JsonResponse({"error": "Invalid device type."}, status=400)

        model = MODEL_CHOICES[device_type][granularity]
        table_name = model._meta.db_table
        time_column = model._meta.get_field("created_datetime").column
        parameter_columns = PARAMETER_COLUMNS[granularity]
        available_parameters = [
            parameter
            for parameter in MODEL_CHOICES[device_type]["parameters"]
            if parameter in parameter_columns
        ]
        selected_parameters = [
            parameter for parameter in parameters if parameter in available_parameters
        ] or available_parameters

        rows = fetch_chart_rows(
            table_name,
            time_column,
            device_id,
            start_date,
            end_date,
            {
                parameter: parameter_columns[parameter]
                for parameter in selected_parameters
            },
        )

        row_labels = [
            row["created_datetime"].strftime("%Y-%m-%d %H:%M:%S") for row in rows
        ]
        labels = sorted(set(labels).union(row_labels))
        values_by_label = dict(zip(row_labels, rows))

        for parameter in selected_parameters:
            series.append(
                {
                    "label": f"{device_type} {device_id} - {PARAMETER_LABELS[parameter]}",
                    "parameter": parameter,
                    "values_by_label": values_by_label,
                }
            )

    datasets = [
        {
            "label": item["label"],
            "data": [
                item["values_by_label"].get(label, {}).get(item["parameter"])
                for label in labels
            ],
        }
        for item in series
    ]

    return JsonResponse(
        {
            "labels": labels,
            "datasets": datasets,
        }
    )


def fetch_chart_rows(
    table_name,
    time_column,
    device_id,
    start_date,
    end_date,
    selected_columns,
):
    quote = connection.ops.quote_name
    select_columns = [
        f"{quote(column)} AS {quote(parameter)}"
        for parameter, column in selected_columns.items()
    ]
    sql = f"""
        SELECT
            {quote(time_column)} AS created_datetime,
            {", ".join(select_columns)}
        FROM {quote(table_name)}
        WHERE
            {quote("device_id")} = %s
            AND {quote(time_column)} >= %s
            AND {quote(time_column)} <= %s
        ORDER BY {quote(time_column)} ASC
    """

    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, [device_id, start_date, end_date])
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
    except DatabaseError:
        return []
