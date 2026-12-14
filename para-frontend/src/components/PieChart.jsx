import React, { useState, useEffect } from "react";
import { Chart as ChartJS, ArcElement, Tooltip, Legend } from "chart.js";
import { Pie } from "react-chartjs-2";

ChartJS.register(ArcElement, Tooltip, Legend);

const PieChart = (props) => {
  const [countOfGoodDays, setCountOfGoodDays] = useState(0);
  const [countOfAcceptableDays, setCountOfAcceptableDays] = useState(0);
  const [
    countOfUnhealthyForSpecialGroupsDays,
    setCountOfUnhealthyForSpecialGroupsDays,
  ] = useState(0);
  const [countOfUnhealthyDays, setCountOfUnhealthyDays] = useState(0);
  const [countOfExtremelyUnhealthyDays, setCountOfExtremelyUnhealthyDays] =
    useState(0);
  const [countOfHazardousDays, setCountOfHazardousDays] = useState(0);
  const [countOfUnknownDays, setCountOfUnknownDays] = useState(0);

  useEffect(() => {
    const sevenDayAqiData = [
      { aqi: 42 },
      { aqi: 92 },
      { aqi: 122 },
      { aqi: 30 },
      { aqi: 170 },
      { aqi: 250 },
      { aqi: 40 },
    ];

    let countOfGoodDays = 0;
    let countOfAcceptableDays = 0;
    let countOfUnhealthyForSpecialGroupsDays = 0;
    let countOfUnhealthyDays = 0;
    let countOfExtremelyUnhealthyDays = 0;
    let countOfHazardousDays = 0;
    let countOfUnknownDays = 0;

    sevenDayAqiData.slice(0, 7).forEach((day) => {
      if (day.aqi <= 50) {
        countOfGoodDays++;
      } else if (day.aqi > 50 && day.aqi <= 100) {
        countOfAcceptableDays++;
      } else if (day.aqi > 100 && day.aqi <= 150) {
        countOfUnhealthyForSpecialGroupsDays++;
      } else if (day.aqi > 150 && day.aqi <= 200) {
        countOfUnhealthyDays++;
      } else if (day.aqi > 200 && day.aqi <= 300) {
        countOfExtremelyUnhealthyDays++;
      } else if (day.aqi > 300) {
        countOfHazardousDays++;
      } else {
        countOfUnknownDays++;
      }
    });

    setCountOfGoodDays(countOfGoodDays);
    setCountOfAcceptableDays(countOfAcceptableDays);
    setCountOfUnhealthyForSpecialGroupsDays(
      countOfUnhealthyForSpecialGroupsDays
    );
    setCountOfUnhealthyDays(countOfUnhealthyDays);
    setCountOfExtremelyUnhealthyDays(countOfExtremelyUnhealthyDays);
    setCountOfHazardousDays(countOfHazardousDays);
    setCountOfUnknownDays(countOfUnknownDays);
  }, []);

  const sevenDayData = [
    countOfGoodDays,
    countOfAcceptableDays,
    countOfUnhealthyForSpecialGroupsDays,
    countOfUnhealthyDays,
    countOfExtremelyUnhealthyDays,
    countOfHazardousDays,
    countOfUnknownDays,
  ];

  const colorsOfPieChart = [
    "#0f9d63",
    "#ffd700",
    "#ff8c00",
    "#ff0000",
    "#800080",
    "#a52a2a",
    "#8f8f8f",
  ];

  const data = {
    labels: [
      "پاک",
      "قابل قبول",
      "ناسالم برای گروه های حساس",
      "ناسالم",
      "بسیار ناسالم",
      "خطرناک",
      "نامعلوم",
    ],
    datasets: [
      {
        data: sevenDayData,
        backgroundColor: colorsOfPieChart,
        borderColor: colorsOfPieChart,
        borderWidth: 1,
      },
    ],
  };

  return (
    <Pie
      className="my-5 mx-auto bg-light"
      style={{ minWidthwidth: 100, height: "auto" }}
      data={data}
      options={{
        lineAt: 100,
        responsive: true,
        plugins: {
          title: {
            display: true,
            text: "وضعیت هوا در هفته اخیر",
            padding: 10,
          },
          legend: {
            position: "bottom",
            display: true,
            textDirection: "rtl",
            rtl: true, // Set the RTL property directly
            labels: {
              padding: 10, // Adjust the padding to set the margin
            },
          },
        },
      }}
    ></Pie>
  );
};

export default PieChart;
