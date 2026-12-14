import { getDevices } from "./api.js";
import { state } from "./state.js";
import { renderParameterControls } from "./parameters.js";
import { saveCurrentFilters } from "./persistence.js";

export async function initializeDevices() {

    const data = await getDevices();

    state.devices = data.devices;
    state.parameters = data.parameters;

    createTomSelect(
        "#devices",
        Object.values(data.devices).flat(),
        "selectedDevices"
    );

}

function createTomSelect(selector, devices, stateKey) {

    state.deviceSelect = new TomSelect(selector, {

        options: devices,

        valueField: "id",

        labelField: "name",

        searchField: "name",

        optgroupField: "device_type",

        optgroups: Object.keys(state.devices).map((deviceType) => ({
            value: deviceType,
            label: deviceType,
        })),

        plugins: ["remove_button"],

        maxOptions: 500,

        onChange(values) {

            state[stateKey] = values;

            renderParameterControls();
            saveCurrentFilters();

        }

    });

}
