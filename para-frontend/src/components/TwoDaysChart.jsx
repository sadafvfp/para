import React, { useEffect, useState } from "react";
import { Bar } from "react-chartjs-2";
import { useSelector } from "react-redux";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from "chart.js";

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend
);

const TwoDaysChart = () => {
  const setTheColorOfAqi = (x) => {
    if (x <= 50) {
      return "#0f9d63";
    } else if (x > 50 && x <= 100) {
      return "#ffd700";
    } else if (x > 100 && x <= 150) {
      return "#ff8c00";
    } else if (x > 150 && x <= 200) {
      return "#ff0000";
    } else if (x > 200 && x <= 300) {
      return "#800080";
    } else if (x > 300) {
      return "#a52a2a";
    } else {
      return "#8f8f8f";
    }
  };
  let [aqiColors, setAqiColors] = useState([]);
  const [APIData, setAPIData] = useState();

  const stationsData = []
    .concat(APIData)
    .sort((a, b) => (a.AQI > b.AQI ? 1 : -1));
  let theSpecificStation = stationsData.find(
    (x) => x.routeUrl === props.theRouteUrl
  );

  useEffect(() => {
    axios("twoDaysAPI")
      .get()
      .then((res) => setAPIData(res.data));
  }, []);

  const labels = ["AQI"];

  const data = {
    labels,
    datasets: [
      {
        label: "در 48 ساعت گذشته AQI میانگین ساعتی",
        barPercentage: 2.5,
        barThickness: 30,
        maxBarThickness: 55,
        minBarLength: 10,
        data: [theSpecificStation.AQI],
        backgroundColor: aqiColors,
      },
    ],
  };

  return <div></div>;
};

export default TwoDaysChart;
