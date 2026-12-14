export function initializeDatePickers() {

    flatpickr("#startDate", {

        enableTime: true,

        time_24hr: true,

        dateFormat: "Y-m-d H:i",

    });

    flatpickr("#endDate", {

        enableTime: true,

        time_24hr: true,

        dateFormat: "Y-m-d H:i",

    });

}