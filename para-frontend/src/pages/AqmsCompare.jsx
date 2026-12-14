import React, { useState, useEffect, useCallback } from "react";
import axios from "axios";
import { Line } from "react-chartjs-2";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Title,
  Tooltip,
  Legend,
} from "chart.js";

// Register necessary chart components
ChartJS.register(
  CategoryScale,
  LinearScale,
  LineElement,
  PointElement,
  Title,
  Tooltip,
  Legend
);

const SortChartLabels = (labels, dataType, rangeType) => {
  const convertToJalali = (x) => {
    if (!x) return "";
    const datePart = x.slice(0, 10);
    const timePart = x.slice(11, 19);
    const formattedDate = new Intl.DateTimeFormat("fa-IR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).format(new Date(datePart));
    return `${formattedDate} (${timePart})`;
  };

  const reversedLabels = labels.map((date) => convertToJalali(date)).reverse();
  let indexOfShownLabels = 0;

  if (dataType === "online" && rangeType === "daily") indexOfShownLabels = 60;
  else if (dataType === "online" && rangeType === "custom3DaysLimit")
    indexOfShownLabels = 180;
  else if (dataType === "hourly" && rangeType === "daily")
    indexOfShownLabels = 1;
  else if (dataType === "hourly" && rangeType === "weekly")
    indexOfShownLabels = 24;
  else if (dataType === "hourly" && rangeType === "custom30DaysLimit")
    indexOfShownLabels = 24;
  else if (dataType === "hourly" && rangeType === "monthly")
    indexOfShownLabels = 72;
  else if (dataType === "daily" && rangeType !== "yearly")
    indexOfShownLabels = 3;
  else if (dataType === "daily" && rangeType === "yearly")
    indexOfShownLabels = 7;

  return { persianLabels: reversedLabels, indexOfShownLabels };
};
const tokenStr = "89e0695ab91ecfafb088c1da4d1c0b4754dd6531";

// Main App component
const App = () => {
  const [stations, setStations] = useState([]); // State to store stations
  const [paraInfo, setParaInfo] = useState([]);
  const [selectedStation, setSelectedStation] = useState(""); // State for selected station
  const [stationsError, setStationsError] = useState(null); // State for errors
  const [stationsLoading, setStationsLoading] = useState(true); // State for loading
  const [selectedAqmsId, setSelectedAqmsId] = useState();
  const [selectedParaDevice, setSelectedParaDevice] = useState(""); // State for selected station
  const [selectedParaId, setSelectedParaId] = useState(); // State for selected station
  const [aqmsLocation, setAqmsLocation] = useState(null);
  const [ParaLocation, setParaLocation] = useState(null);
  const [distance, setDistance] = useState(null);
  const [ParaStationName, setParaStationName] = useState("");
  const [aqiType, setAqiType] = useState("pm25");
  let titleText;
  if (aqiType === "PM25") {
    titleText = "شاخص PM2.5";
  } else if (aqiType === "PM10") {
    titleText = "شاخص PM10";
  }

  // Fetch stations on component mount
  useEffect(() => {
    const fetchStations = async () => {
      try {
        // console.log("Fetching stations...");
        const response = await axios.get(
          "https://back.para-payesh.com/daq/air_aqms/?granularity=4"
        ); // Replace with your API endpoint
        setStations(response.data.data); // Assuming the API returns a list of stations
        setStationsLoading(false);
        console.log("Stations fetched successfully:", response.data.data);
      } catch (err) {
        setError("Failed to fetch stations");
        setStationsLoading(false);
        // console.log("Error fetching stations:", err);
      }
    };

    const fetchParaInfo = async () => {
      try {
        // console.log("Fetching info...");
        const response = await axios.get(
          "https://back.para-payesh.com/kwz/info"
        );
        setParaInfo(response.data.results); // Assuming the API returns a list of stations
        // console.log("info...", response.data.results);
      } catch (err) {}
    };
    fetchStations();
    fetchParaInfo();
  }, []);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [currentAqmsPageData, setCurrentAqmsPageData] = useState([]);
  const [currentParaPageData, setCurrentParaPageData] = useState([]);

  const fetchAqmsChartData = useCallback(async () => {
    // console.log("Fetching AQMS chart data...");
    setLoading(true);
    setError(null);
    const apiURL = `https://back.para-payesh.com/daq/history/${selectedAqmsId}/4?start_date=2024-11-21 00:00:00&end_date=2024-12-13 00:00:00`;
    let allData = [];

    try {
      const response = await axios.get(apiURL, {
        headers: { Authorization: `Token ${tokenStr}` },
      });
      allData = response.data.results;

      const totalCount = response.data.count;
      const totalPages = Math.ceil(totalCount / 50);

      for (let page = 2; page <= totalPages; page++) {
        const pageUrl = `${apiURL}&page=${page}`;
        const pageResponse = await axios.get(pageUrl, {
          headers: { Authorization: `Token ${tokenStr}` },
        });
        allData = [...allData, ...pageResponse.data.results];
      }

      setCurrentAqmsPageData(allData);
      // console.log("AQMS chart data fetched:", allData);
    } catch (err) {
      setError("Error loading data");
      // console.log("Error fetching AQMS chart data:", err);
    } finally {
      setLoading(false);
    }
  }, [selectedAqmsId]);

  const fetchParaChartData = useCallback(async () => {
    // console.log("Fetching Para chart data...");
    setLoading(true);
    setError(null);
    const apiURL = `https://back.para-payesh.com/kwz/history/${selectedParaDevice}/${selectedParaId}/4?start_date=2024-11-20 23:00:00&end_date=2024-12-13  23:00:00`;

    let allData = [];

    try {
      const response = await axios.get(apiURL, {
        headers: { Authorization: `Token ${tokenStr}` },
      });
      allData = response.data.results;

      const totalCount = response.data.count;
      const totalPages = Math.ceil(totalCount / 50);

      for (let page = 2; page <= totalPages; page++) {
        const pageUrl = `${apiURL}&page=${page}`;
        const pageResponse = await axios.get(pageUrl, {
          headers: { Authorization: `Token ${tokenStr}` },
        });
        allData = [...allData, ...pageResponse.data.results];
      }

      setCurrentParaPageData(allData);
      // console.log("Para chart data fetched:", allData);
    } catch (err) {
      setError("Error loading data");
      // console.log("Error fetching Para chart data:", err);
    } finally {
      setLoading(false);
    }
  }, [selectedParaDevice, selectedParaId]);

  const [aqmsData, setAqmsData] = useState([]);
  const [paraData, setParaData] = useState([]);

  useEffect(() => {
    if (aqiType === "PM25") {
      setAqmsData(currentAqmsPageData.map((item) => item.pm25));
      setParaData(currentParaPageData.map((item) => item.PM25AQI));
    } else if (aqiType === "PM10") {
      setAqmsData(currentAqmsPageData.map((item) => item.pm10));
      setParaData(currentParaPageData.map((item) => item.PM10AQI));
    }
  }, [aqiType, currentAqmsPageData, currentParaPageData]);

  const labels = currentAqmsPageData.map((item) => item.ccreated_datetime);
  const sortedChartLabels = SortChartLabels(labels, "hourly", "monthly");
  const chartData = {
    labels: sortedChartLabels.persianLabels,
    datasets: [
      {
        data: aqmsData.reverse(),
        label: `ایستگاه ${selectedStation} (سامانه محیط زیست)`,
        borderColor: "rgba(52, 137, 186, 1)",
        fill: false,
        tension: 0.1,
      },

      {
        data: paraData.reverse(),
        label: `ایستگاه ${ParaStationName} (شرکت فن پایا) `,
        borderColor: "rgba(255, 5, 151, 0.6)",
        fill: false,
        tension: 0.1,
      },
    ],
  };

  // Handle dropdown selection
  const handleStationChange = (e) => {
    // console.log("Selected station:", e.target.value);
    setSelectedStation(e.target.value);
    const theSelectedStationObject = stations.find(
      (station) => station.stationname === e.target.value
    );
    // console.log("Selected station object:", theSelectedStationObject);
    setSelectedAqmsId(theSelectedStationObject.device_id);
    setAqmsLocation([
      theSelectedStationObject.lat,
      theSelectedStationObject.long,
    ]);
  };

  const handleParaDeviceChange = (e) => {
    // console.log("Selected Para device:", e.target.value);
    setSelectedParaDevice(e.target.value);
  };

  const handleParaIdChange = (e) => {
    // console.log("Selected Para ID:", e.target.value);
    setSelectedParaId(e.target.value);
  };

  const handleAqiTypeChange = (e) => {
    // console.log("Selected Para ID:", e.target.value);
    setAqiType(e.target.value);
  };

  const findParaInfo = () => {
    if (selectedParaId && selectedParaDevice) {
      const ParaId = Number(selectedParaId); // Ensure selectedParaId is a number
      const specificParaStation = paraInfo.find(
        (station) =>
          station.device_id === ParaId && station.device === selectedParaDevice
      );

      // console.log("Para Info array:", paraInfo);
      // console.log("Selected Device:", selectedParaDevice);
      // console.log("Selected Para ID:", selectedParaId);
      // console.log("Specific Para Station:", specificParaStation);
      setParaStationName(specificParaStation.stationName);
      setParaLocation([
        specificParaStation.latitude,
        specificParaStation.longitude,
      ]);
    }
  };

  // Function to handle form submission
  const handleFormSubmit = (event) => {
    event.preventDefault(); // Prevent the default form submission behavior
    // console.log("Form submitted, fetching chart data...");

    // Call the data-fetching functions
    fetchAqmsChartData();
    // fetchFanPayaChartData(); // Uncomment if you want to call this function
    fetchParaChartData();

    findParaInfo();
  };

  const calculateHaversineDistance = ([lat1, lon1], [lat2, lon2]) => {
    const toRadians = (deg) => (deg * Math.PI) / 180;

    const R = 6371; // Earth's radius in kilometers
    const dLat = toRadians(lat2 - lat1);
    const dLon = toRadians(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(toRadians(lat1)) *
        Math.cos(toRadians(lat2)) *
        Math.sin(dLon / 2) *
        Math.sin(dLon / 2);
    const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    return R * c; // Distance in kilometers
  };

  useEffect(() => {
    if (ParaLocation !== null && aqmsLocation !== null) {
      const calculatedDistance = Number(
        calculateHaversineDistance(ParaLocation, aqmsLocation)
      ).toFixed(2);
      setDistance(calculatedDistance);
      console.log(calculatedDistance);
    }
  }, [ParaLocation, aqmsLocation]);

  useEffect(() => {}, [selectedAqmsId, selectedParaDevice, selectedParaId]);

  return (
    <div
      style={{
        width: "100vw", // Full width of the viewport
        height: "95vh", // Full height of the viewport
        paddingBottom: 80,
        paddingTop: 0,
        paddingLeft: 10,
        paddingRight: 10,
        boxSizing: "border-box", // Ensures padding is included in height calculation
      }}
    >
      <form onSubmit={handleFormSubmit} className="container mb-5">
        <div className="row g-2 align-items-center ">
          {/* Station Selection */}
          <div className="col">
            {!stationsLoading &&
            !stationsError &&
            Array.isArray(stations) &&
            stations.length > 0 ? (
              <select
                className="form-select"
                value={selectedStation}
                onChange={handleStationChange}
              >
                <option value="" disabled>
                  انتخاب ایستگاه AQMS
                </option>
                {stations.map((station) => (
                  <option key={station.device_id} value={station.stationname}>
                    {station.statename} - {station.stationname} -{" "}
                    {station.device_id}
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-muted">Loading...</p>
            )}
          </div>

          {/* Device Selection */}
          <div className="col">
            <select
              className="form-select"
              value={selectedParaDevice}
              onChange={handleParaDeviceChange}
            >
              <option value="" disabled>
                دستگاه فن پایا
              </option>
              <option value="SAPA">SAPA</option>
              <option value="ESPS">ESPS</option>
              <option value="OSPM">OSPM</option>
            </select>
          </div>

          {/* Device ID */}
          <div className="col">
            <input
              type="number"
              className="form-control"
              id="deviceId"
              name="deviceId"
              placeholder="ID دستگاه فن پایا"
              min="100"
              max="200"
              onBlur={handleParaIdChange}
            />
          </div>

          {/* Parameter Selection */}
          <div className="col">
            <select
              className="form-select"
              value={aqiType}
              onChange={handleAqiTypeChange}
            >
              <option value="PM25">PM 2.5</option>
              <option value="PM10">PM 10</option>
            </select>
          </div>

          {/* Submit Button */}
          <div className="col-auto">
            <button type="submit" className="btn btn-primary">
              Submit
            </button>
          </div>
        </div>
      </form>

      {loading ? (
        <p>Loading data...</p>
      ) : error ? (
        <p>{error}</p>
      ) : (
        <Line
          data={chartData}
          options={{
            responsive: true,
            maintainAspectRatio: false, // Ensures it takes the full container height
            scales: {
              x: { stacked: false },
              y: { stacked: false },
            },
            plugins: {
              title: {
                display: true,
                text: titleText,
                font: {
                  size: 24, // Adjust this value to make the title bigger
                  weight: "bold", // Optional: Makes the title bold
                },
              },
              legend: {
                display: true,
                labels: {
                  font: {
                    size: 18, // Adjust this value to make the legend text bigger
                    weight: "bold", // Optional: Makes the legend labels bold
                  },
                },
              },
            },
          }}
        />
      )}
      <div style={{ display: "flex" }}>
        <p
          style={{
            marginLeft: "auto",
            marginRight: "auto",
            fontWeight: "bold",
          }}
          dir="rtl"
        >
          فاصله دو ایستگاه : ~{distance} کیلومتر
        </p>

        <p
          style={{
            marginLeft: "auto",
            marginRight: "auto",
            fontWeight: "bold",
          }}
          dir="rtl"
        >
          بازه انتخابی از 1 آذر 1403 تا 23 آذر 1403
        </p>
      </div>
      {/* <div style={{ display: "flex" }}>
        <p
          style={{
            marginLeft: "auto",
            marginRight: "auto",
            fontWeight: "bold",
          }}
          dir="rtl"
        >
          ** به نظر میرسد که ایستگاه شاهرود سازمان محیط زیست در این بازه دچار
          نقص فنی شده است.
        </p>
      </div> */}
      {/*  <div style={{ display: "flex" }}>
          <p
            style={{
              marginLeft: "auto",
              marginRight: "auto",
              fontWeight: "bold",
            }}
            dir="rtl"
          ></p>
       
      </div> */}
    </div>
  );
};

export default App;
