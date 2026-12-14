export async function getDevices() {

    const response = await fetch("/dashboard/devices/");

    if (!response.ok) {
        throw new Error("Cannot load devices.");
    }

    return await response.json();

}

export async function getChartData(params) {

    const response = await fetch(`/dashboard/chart-data/?${params.toString()}`);

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Cannot load chart data.");
    }

    return data;

}
