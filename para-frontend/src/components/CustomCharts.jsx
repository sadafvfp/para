import React from "react";
import { Scatter } from "react-chartjs-2";
import "bootstrap/dist/css/bootstrap.min.css";

const ScatterPlotChart = ({ data }) => {
  // Data format: [{x: number, y: number}, {x: number, y: number}, ...]
  const chartData = {
    datasets: [
      {
        label: "Scatter Plot",
        data: data,
        backgroundColor: "rgba(75,192,192,0.4)",
        borderColor: "rgba(75,192,192,1)",
        borderWidth: 1,
      },
    ],
  };

  const chartOptions = {
    scales: {
      xAxes: [
        {
          type: "linear",
          position: "bottom",
          scaleLabel: {
            display: true,
            labelString: "X Axis",
          },
        },
      ],
      yAxes: [
        {
          scaleLabel: {
            display: true,
            labelString: "Y Axis",
          },
        },
      ],
    },
  };

  return (
    <div className="container">
      <div className="row justify-content-center">
        <div className="col-md-8">
          <div className="card mt-4">
            <div className="card-body">
              <h5 className="card-title">Scatter Plot Chart</h5>
              <div className="chart-container">
                <Scatter data={chartData} options={chartOptions} />
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ScatterPlotChart;
