// document.addEventListener("DOMContentLoaded", () => {

//     console.log("Dashboard initialized");

//     flatpickr("#startDate", {
//         enableTime: true,
//         dateFormat: "Y-m-d H:i",
//         time_24hr: true
//     });

//     flatpickr("#endDate", {
//         enableTime: true,
//         dateFormat: "Y-m-d H:i",
//         time_24hr: true
//     });

// });

import { initializeDatePickers } from "./dates.js";
import { initializeDevices } from "./devices.js";
import { initializeChartForm } from "./chart.js";
import { initializeFilterPersistence, loadSavedFilters, restoreSavedFilters } from "./persistence.js";

document.addEventListener("DOMContentLoaded", async () => {

    initializeDatePickers();

    await initializeDevices();

    restoreSavedFilters(loadSavedFilters());

    initializeFilterPersistence();

    initializeChartForm();

});
