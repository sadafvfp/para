import React from "react";
import { Bar } from "react-chartjs-2";

const BarChart = ({ labels, data, type, parameter }) => {
  const chartData = {
    labels: labels,
    datasets: [
      {
        label: parameter,
        backgroundColor: "rgba(75,192,192,1)",
        borderColor: "rgba(0,0,0,1)",
        borderWidth: 1,
        data: data,
      },
    ],
  };

  const options = {
    title: {
      display: true,
      text: { parameter },
      fontSize: 20,
    },
    legend: {
      display: true,
      position: "bottom",
    },
  };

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
  return (
    <div className="container mt-5">
      <div className="row justify-content-center">
        <div className="col-md-8">
          {type === "bar" ? <Bar data={chartData} options={options} /> : ""}
        </div>
      </div>
    </div>
  );
};

export default BarChart;
