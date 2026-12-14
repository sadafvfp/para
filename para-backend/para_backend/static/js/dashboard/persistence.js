import { state } from "./state.js";
import { renderParameterControls } from "./parameters.js";

const STORAGE_KEY = "dashboard.chartFilters";

export function loadSavedFilters() {

    try {
        return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
    } catch {
        return {};
    }

}

export function saveCurrentFilters() {

    const filters = {
        devices: state.selectedDevices,
        parameters: state.selectedParameters,
        granularity: document.querySelector("#granularity").value,
        startDate: document.querySelector("#startDate").value,
        endDate: document.querySelector("#endDate").value,
    };

    localStorage.setItem(STORAGE_KEY, JSON.stringify(filters));

}

export function restoreSavedFilters(filters) {

    const devices = Object.values(state.devices).flat();
    const availableDeviceIds = new Set(devices.map((device) => device.id));
    const savedDevices = (filters.devices || []).filter((device) => availableDeviceIds.has(device));

    state.selectedDevices = savedDevices;
    state.selectedParameters = filters.parameters || {};

    if (state.deviceSelect) {
        state.deviceSelect.setValue(savedDevices, true);
    }

    setInputValue("#granularity", filters.granularity);
    setInputValue("#startDate", filters.startDate);
    setInputValue("#endDate", filters.endDate);

    renderParameterControls();

}

export function initializeFilterPersistence() {

    ["#granularity", "#startDate", "#endDate"].forEach((selector) => {
        document.querySelector(selector).addEventListener("change", saveCurrentFilters);
    });

}

function setInputValue(selector, value) {

    if (!value) {
        return;
    }

    const input = document.querySelector(selector);

    if (input?._flatpickr) {
        input._flatpickr.setDate(value, false);
        return;
    }

    if (input) {
        input.value = value;
    }

}
