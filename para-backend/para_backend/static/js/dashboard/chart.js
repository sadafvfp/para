import { getChartData } from "./api.js";
import { state } from "./state.js";
import { saveCurrentFilters } from "./persistence.js";

const COLORS = [
    "#2563eb",
    "#16a34a",
    "#dc2626",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#4b5563",
    "#be123c",
];

export function initializeChartForm() {

    const form = document.querySelector("#chartForm");
    const message = document.querySelector("#chartMessage");
    const submitButton = document.querySelector("#showChart");

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        message.className = "alert alert-info";
        message.textContent = "Loading chart data...";
        submitButton.disabled = true;

        const params = new URLSearchParams();
        state.selectedDevices.forEach((device) => params.append("devices", device));

        Object.entries(state.selectedParameters)
            .filter(([, selected]) => selected)
            .forEach(([parameter]) => params.append("parameters", parameter));

        params.set("granularity", document.querySelector("#granularity").value);
        params.set("start_date", document.querySelector("#startDate").value);
        params.set("end_date", document.querySelector("#endDate").value);

        saveCurrentFilters();

        try {
            const data = await getChartData(params);
            drawChart(data);

            message.className = "alert alert-success";
            if (!data.datasets.length) {
                message.textContent = "No data found for these filters.";
            } else {
                message.textContent = "Chart updated.";
            }
        } catch (error) {
            message.className = "alert alert-danger";
            message.textContent = error.message;
        } finally {
            submitButton.disabled = false;
        }
    });

}

function drawChart(data) {

    const canvas = document.querySelector("#chartCanvas");
    const stage = document.querySelector("#chartStage");
    const xPointWidth = Number(stage.dataset.xPointWidth) || 110;
    const yDatasetHeight = Number(stage.dataset.yDatasetHeight) || 130;
    const chartWidth = Math.max(900, data.labels.length * xPointWidth);
    const chartHeight = Math.max(520, 260 + (data.datasets.length * yDatasetHeight));

    stage.style.width = `${chartWidth}px`;
    stage.style.height = `${chartHeight}px`;

    if (state.chart) {
        state.chart.destroy();
    }

    state.chart = new Chart(canvas, {
        type: "line",
        data: {
            labels: data.labels,
            datasets: data.datasets.map((dataset, index) => ({
                ...dataset,
                borderColor: COLORS[index % COLORS.length],
                backgroundColor: COLORS[index % COLORS.length],
                borderWidth: 2,
                pointRadius: 2,
                pointHoverRadius: 6,
                pointHitRadius: 10,
                tension: 0.25,
                spanGaps: true,
            })),
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            layout: {
                padding: {
                    top: 16,
                    right: 24,
                    bottom: 12,
                    left: 8,
                },
            },
            interaction: {
                intersect: false,
                mode: "index",
            },
            plugins: {
                legend: {
                    labels: {
                        boxWidth: 14,
                        boxHeight: 14,
                        padding: 16,
                    },
                },
                tooltip: {
                    callbacks: {
                        title(items) {
                            return items.length ? `Created datetime: ${items[0].label}` : "";
                        },
                        label(item) {
                            return `${item.dataset.label}: x=${item.label}, y=${item.formattedValue}`;
                        },
                    },
                },
            },
            scales: {
                x: {
                    ticks: {
                        autoSkip: false,
                        maxRotation: 45,
                        minRotation: 45,
                    },
                    title: {
                        display: true,
                        text: "created_datetime",
                    },
                },
                y: {
                    beginAtZero: false,
                    grace: "8%",
                    title: {
                        display: true,
                        text: "Value",
                    },
                },
            },
        },
    });

}
