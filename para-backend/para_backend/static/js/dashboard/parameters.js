import { state } from "./state.js";
import { saveCurrentFilters } from "./persistence.js";

export function renderParameterControls() {

    const container = document.querySelector("#parameterContainer");
    const devices = Object.values(state.devices).flat();
    const selectedDevices = devices.filter((device) => state.selectedDevices.includes(device.id));
    const parameters = new Set();

    selectedDevices.forEach((device) => {
        device.parameters.forEach((parameter) => parameters.add(parameter));
    });

    if (!parameters.size) {
        container.innerHTML = `
            <h5>Parameters</h5>
            <div class="alert alert-secondary">
                Select one or more devices to choose chart parameters.
            </div>
        `;
        state.selectedParameters = {};
        return;
    }

    const controls = [...parameters].map((parameter) => {
        const checked = state.selectedParameters[parameter] !== false ? "checked" : "";
        const label = state.parameters[parameter] || parameter;

        return `
            <label class="parameter-chip btn btn-outline-primary active">
                <input
                    class="form-check-input me-2"
                    type="checkbox"
                    value="${parameter}"
                    ${checked}>
                ${label}
            </label>
        `;
    }).join("");

    container.innerHTML = `
        <h5>Parameters</h5>
        <div class="parameter-list">${controls}</div>
    `;

    container.querySelectorAll("input[type='checkbox']").forEach((input) => {
        state.selectedParameters[input.value] = input.checked;
        input.addEventListener("change", () => {
            state.selectedParameters[input.value] = input.checked;
            saveCurrentFilters();
        });
    });

}
