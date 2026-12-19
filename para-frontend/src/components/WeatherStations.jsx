import React, { useMemo, useCallback } from "react";
import EmptyComponent from "./EmptyComponent";
import { useSelector, shallowEqual } from "react-redux";
import { RiRadioButtonLine } from "react-icons/ri";
import { useNavigate } from "react-router-dom";

const WeatherStations = () => {
  const navigate = useNavigate();

  const navigateToSataHistory = useCallback(
    (station) => {
      const routeParam = station.slug || station.device_id;
      if (routeParam === undefined || routeParam === null) return;
      navigate(`/SATA-history/${routeParam}`, {
        state: {
          device_id: station.device_id,
          device: station.device || "SATA2",
        },
      });
    },
    [navigate]
  );

  // Selectors for data and loading/error states
  const weather = useSelector((state) => state.weather);
  const weatherLoading = weather.weatherLoading;
  const weatherData = weather.weatherData.SATA2 || [];
  const weatherError = weather.weatherError;
  const information = useSelector((state) => state.information);
  const informationData = information.informationData;
  const informationLoading = information.informationLoading;
  const informationError = information.informationError;
  const login = useSelector((state) => state.login);
  const isCompany = login.isCompany;
  const isLoggedIn = login.accessToken;

  const modifiedWeatherData = useMemo(() => {
    if (!Array.isArray(weatherData) || !Array.isArray(informationData))
      return [];
    return weatherData.map((station) => {
      const specificStationInformation = informationData.find(
        (specificStation) =>
          specificStation.device === "SATA2" &&
          Number(specificStation.device_id) === Number(station.device_id)
      );
      return { ...station, ...specificStationInformation };
    });
  }, [weatherData, informationData]);

  // Helper functions
  const PersianSortComparer = useCallback((a, b) => {
    const provinceA = a.province || "";
    const provinceB = b.province || "";
    const cityA = a.city || "";
    const cityB = b.city || "";
    const stationNameA = a.stationName || "";
    const stationNameB = b.stationName || "";

    if (provinceA === provinceB) {
      if (cityA === cityB) return stationNameA.localeCompare(stationNameB);
      return cityA.localeCompare(cityB);
    }
    return provinceA.localeCompare(provinceB);
  }, []);

  const convertToJalali = useCallback((datetime) => {
    const A = datetime.slice(0, 10);
    const B = datetime.slice(11, 19);
    const C = new Date(A);
    const D = new Intl.DateTimeFormat("fa-IR").format(C);
    return `${D} (${B})`;
  }, []);

  const checkOnlineOrOffline = useCallback((datetime) => {
    const diff = new Date() - new Date(datetime);
    return diff < 30 * 60 * 1000; // last 30 minutes
  }, []);

  // Preprocess and sort stations data
  const processedStationsData = useMemo(() => {
    if (!Array.isArray(weatherData) || !Array.isArray(informationData))
      return [];

    return weatherData
      .map((station) => {
        const info = informationData.find(
          (s) =>
            s.device === "SATA2" &&
            Number(s.device_id) === Number(station.device_id)
        );
        return {
          ...station,
          ...info,
          isOnline: checkOnlineOrOffline(station.ccreated_datetime),
          jalaliDate: convertToJalali(station.ccreated_datetime),
        };
      })
      .filter((station) => !station.is_test)
      .sort(PersianSortComparer);
  }, [
    weatherData,
    informationData,
    PersianSortComparer,
    checkOnlineOrOffline,
    convertToJalali,
  ]);

  return (
    <div id="stationTable" className="my-5">
      <div className="container my-5">
        <div className="table-responsive">
          <table className="table table-striped table-bordered table-hover text-center align-middle">
            <thead className="table-light">
              <tr>
                {isCompany && (
                  <>
                    <th className="px-3">وضعیت</th>
                    <th className="px-3">سریال</th>
                    <th className="px-3">دستگاه</th>
                  </>
                )}
                <th className="d-none d-md-table-cell px-3">استان</th>
                <th className="d-none d-md-table-cell px-3">شهر</th>
                <th className="px-3">نام ایستگاه</th>
                {isCompany && <th className="px-3">آخرین داده</th>}
                {isLoggedIn && <th className="px-3">عملیات</th>}
              </tr>
            </thead>
            <tbody>
              {processedStationsData.map((station) => (
                <tr key={station.slug || station.device_id}>
                  {isCompany && (
                    <td
                      className={`px-3 ${
                        station.isOnline ? "text-success" : "text-danger"
                      }`}
                    >
                      <RiRadioButtonLine />
                    </td>
                  )}
                  {isCompany && (
                    <>
                      <td className="px-3">{station.device_id}</td>
                      <td className="px-3">{station.device}</td>
                    </>
                  )}
                  <td className="d-none d-md-table-cell px-3">
                    {station.province}
                  </td>
                  <td className="d-none d-md-table-cell px-3">
                    {station.city}
                  </td>
                  <td className="px-3">{station.stationName}</td>
                  {isCompany && <td className="px-3">{station.jalaliDate}</td>}
                  {isLoggedIn && (
                    <td className="px-3">
                      <button
                        className="btn btn-dark btn-sm"
                        onClick={() => navigateToSataHistory(station)}
                      >
                        اطلاعات ایستگاه
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default WeatherStations;
