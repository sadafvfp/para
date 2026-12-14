import React, { useState, useEffect } from "react";
import { useParams } from "react-router-dom";
import { useSelector } from "react-redux";
import NoAccessPage from "./NoAccessPage";
import IsLoading from "../components/IsLoading";
import PaginationButtonToolbar from "../components/PaginatedButtonToolbar";
import { formatDateAndTimeOnline } from "../components/DateAndTimeFunctions";
import CustomDateInputs from "../components/CustomDateInputs";
import AqiDisplay from "../components/AqiDisplay";
import "react-datepicker/dist/react-datepicker.css";
import useJWTInterceptors from "../authentication/useJWTInterceptors";

const KitStationFullDataPaginated = () => {
  const { theRouteUrl } = useParams();
  const information = useSelector((state) => state.information);
  const informationData = information.informationData;
  // const informationError = information.informationError;
  // const informationLoading = information.informationLoading;
  const isCompany = useSelector((state) => state.login.isCompany);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [device, setDevice] = useState();
  const [excelAPI, setExcelAPI] = useState("");
  const [excelLoading, setExcelLoading] = useState(false);
  const [excelError, setExcelError] = useState(false);
  const [currentPageData, setCurrentPageData] = useState({});
  const [pageNumber, setPageNumber] = useState(1);
  const [totalPageNumber, setTotalPageNumber] = useState(0);
  const [count, setCount] = useState(0);
  const [selectedOption, setSelectedOption] = useState("online");

  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  yesterday.setHours(0, 0, 0, 0);
  const [selectedStartDateAndTime, setSelectedStartDateAndTime] =
    useState(yesterday);
  const [selectedEndDateAndTime, setSelectedEndDateAndTime] = useState(
    new Date()
  );

  const baseURL = process.env.REACT_APP_BASE_URL;

  const convertToJalali = (x) => {
    const A = x.slice(0, 10);
    const B = x.slice(11, 19);
    const C = new Date(A);
    const D = new Intl.DateTimeFormat("fa-IR").format(C);
    const E = D.concat(" ", "(", B, ")");
    return E;
  };

  const fetchOnlineData = async (url) => {
    setLoading(true);
    console.log(url);
    try {
      const response = await useJWTInterceptors.get(url); // Use useJWTInterceptors instead of axios
      setCurrentPageData(response.data.results);
      setTotalPageNumber(Math.ceil(response.data.count / 100));
      setLoading(false);
    } catch (error) {
      setError(error);
      setPageNumber(1);
      setLoading(false);
    }
  };

  useEffect(() => {
    if (informationData) {
      const theSpecificStation = informationData.find(
        (x) => x.slug === theRouteUrl
      );
      if (theSpecificStation) {
        const deviceName = theSpecificStation.device;
        setDevice(deviceName);
        const deviceNumber = theSpecificStation.device_id;
        const theOnlineDataApiURLString = `${baseURL}test/${deviceName}/${deviceNumber}?start_date=${formatDateAndTimeOnline(
          selectedStartDateAndTime
        )}&end_date=${formatDateAndTimeOnline(
          selectedEndDateAndTime
        )}&page=${pageNumber}`;
        fetchOnlineData(theOnlineDataApiURLString);

        setExcelAPI(
          `${baseURL}${deviceName.toLowerCase()}_excel/?device_id=${deviceNumber}&start_date=${formatDateAndTimeOnline(
            selectedStartDateAndTime
          )}&end_date=${formatDateAndTimeOnline(
            selectedEndDateAndTime
          )}&granularity=10`
        );
      }
    }
  }, [isCompany, informationData, pageNumber, currentPageData?.length, count]);

  const downloadExcelReport = async () => {
    setExcelLoading(true);

    try {
      // Make a GET request to the server to fetch the Excel file
      const response = await useJWTInterceptors.get(excelAPI, {
        responseType: "blob", // set responseType to 'blob' for binary data
      });

      // Create a blob from the binary data received in the response
      const blob = new Blob([response.data], {
        type: response.headers["content-type"],
      });

      // Create a URL for the blob and use it to create a link element
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");

      // Set the link's properties for download
      link.href = url;
      link.download = `${formatDateAndTimeOnline(
        selectedStartDateAndTime
      )}_${formatDateAndTimeOnline(selectedEndDateAndTime)}.xlsx`; // specify the desired file name

      // Append the link to the document body and trigger a click to start download
      document.body.appendChild(link);
      link.click();

      // Clean up the created elements after the download is initiated
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch (error) {
      // console.error("Error downloading Excel report:", error);
      setExcelError(error);
      // Handle the error (e.g., show a user-friendly message)
    } finally {
      setExcelLoading(false);
    }
    // console.log("excelLoading:", excelLoading);
  };

  useEffect(() => {
    if (informationData) {
      const theSpecificStation = informationData.find(
        (x) => x.slug === theRouteUrl
      );
      if (theSpecificStation) {
        const deviceName = theSpecificStation.device;
        setDevice(deviceName);
        const deviceNumber = theSpecificStation.device_id;
        const theOnlineDataApiURLString = `${baseURL}history/${deviceName}/${deviceNumber}/0?start_date=${formatDateAndTimeOnline(
          selectedStartDateAndTime
        )}&end_date=${formatDateAndTimeOnline(
          selectedEndDateAndTime
        )}&page=${pageNumber}`;
        fetchOnlineData(theOnlineDataApiURLString);

        setExcelAPI(
          `${baseURL}${deviceName.toLowerCase()}_excel/?device_id=${deviceNumber}&start_date=${formatDateAndTimeOnline(
            selectedStartDateAndTime
          )}&end_date=${formatDateAndTimeOnline(
            selectedEndDateAndTime
          )}&granularity=0`
        );
      }
    }
  }, [
    isCompany,
    informationData,
    pageNumber,
    selectedStartDateAndTime,
    selectedEndDateAndTime,
  ]);

  if (!isCompany) {
    return <NoAccessPage />;
  } else if (loading && isCompany) {
    return <IsLoading />;
  } else if (currentPageData && isCompany) {
    return (
      <div className="container-fluid p-2 text-medium">
        <div className="row">
          <CustomDateInputs
            type="test"
            startDateAndTime={selectedStartDateAndTime}
            endDateAndTime={selectedEndDateAndTime}
            setSelectedStartDateAndTime={setSelectedStartDateAndTime}
            setSelectedEndDateAndTime={setSelectedEndDateAndTime}
            setCount={setCount}
            count={count}
            excelLoading={excelLoading}
            downloadExcelReport={downloadExcelReport}
            pageNumber={pageNumber}
            setPageNumber={setPageNumber}
            selectedOption={selectedOption}
            setSelectedOption={setSelectedOption}
          />
          <div className="col-lg-9 col-xl-10 " style={{ overflowX: "scroll" }}>
            <div dir="ltr" className="mb-1 d flex">
              {currentPageData.length > 0 ? (
                <PaginationButtonToolbar
                  setSelectedStartDateAndTime
                  selectedOption="online"
                  pageNumber={pageNumber}
                  totalPageNumber={totalPageNumber}
                  setPageNumber={setPageNumber}
                />
              ) : (
                ""
              )}
            </div>
            <div className="bg-secondary p-1">
              <table
                id="dtBasicExample"
                className="table bg-light table-striped table-bordered table-sm mx-auto text-center"
                style={{ overflowX: "scroll", maxWidth: "screen" }}
                cellSpacing="0"
                dir="rtl"
                width="90%"
              >
                <thead>
                  <tr>
                    {device === "BNZN" ? (
                      <>
                        <th className=" p-3">B</th>
                        <th className=" p-3">CO</th>
                        <th className=" p-3">Temp</th>
                        <th className=" p-3">Press</th>
                      </>
                    ) : (
                      ""
                    )}

                    {device === "OSPM" ||
                    device === "ESPS" ||
                    device === "SAPA" ? (
                      <>
                        <th className=" p-3">شاخص AQI</th>
                        <th className=" p-3">آلاینده عامل</th>
                      </>
                    ) : (
                      ""
                    )}
                    {device === "SATA" || device === "SAPA" ? (
                      <>
                        <th className=" p-3">CO</th>

                        <th className=" p-3">O3</th>

                        <th className=" p-3">
                          NO<sub>2</sub>
                        </th>

                        <th className=" p-3">
                          SO<sub>2</sub>
                        </th>
                      </>
                    ) : (
                      ""
                    )}

                    {device === "OPSGA" ? (
                      <>
                        <th className="small p-1 p-md-3">O2</th>
                        <th className="small p-1 p-md-3">CO</th>
                        <th className="small p-1 p-md-3">NO</th>
                        <th className="small p-1 p-md-3">NO2</th>
                        <th className="small p-1 p-md-3">SO2</th>
                        <th className="small p-1 p-md-3">Flow</th>
                      </>
                    ) : (
                      ""
                    )}

                    {device !== "OSPL" &&
                    device !== "BNZN" &&
                    device !== "OPSGA" ? (
                      <>
                        <th className=" p-3">PM2.5</th>
                        <th className=" p-3">PM10</th>
                      </>
                    ) : (
                      ""
                    )}

                    {device === "OSPL" ? <th className=" p-3">SPL</th> : ""}

                    {device === "BNZN" || device === "OPSGA" ? (
                      ""
                    ) : (
                      <th className=" p-3">دما</th>
                    )}

                    {device === "BNZN" || device === "OPSGA" ? (
                      ""
                    ) : (
                      <th className=" p-3">رطوبت</th>
                    )}

                    <th className=" p-3">تاریخ و ساعت</th>
                  </tr>
                </thead>

                {/* <tbody>
                  {currentPageData.map((station) =>
                    station.spl ||
                    station.B ||
                    station.pm25 ||
                    station.no ||
                    station.co ? (
                      <tr
                        key={
                          station.ccreated_datetime || station.created_datetime
                        }
                      >
                        {station.B !== null && station.B !== undefined ? (
                          <td>
                            <p>
                              {Number(station.B).toFixed(2)}
                              <sub>%RH</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.CO !== null && station.CO !== undefined ? (
                          <td>
                            <p>
                              {Number(station.CO).toFixed(2)}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.temp !== null && station.temp !== undefined ? (
                          <td>
                            <p>
                              <sub>℃</sub>
                              {Number(station.temp).toFixed(2)}
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.press !== null &&
                        station.press !== undefined ? (
                          <td>
                            <p>
                              {Number(station.press).toFixed(2)}
                              <sub>kPa</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {device !== "OPSGA" &&
                        device !== "OSPL" &&
                        device !== "BNZN" &&
                        station.AQI !== null &&
                        station.AQI !== undefined ? (
                          <td className="text-center px-md-3 align-baseline">
                            <AqiDisplay AQI={station.AQI} />
                          </td>
                        ) : (
                          ""
                        )}

                        {device === "SAPA" ||
                        device === "ESPS" ||
                        device === "OSPM" ||
                        device === "SATA" ? (
                          <>
                            {(station.mainPollutant != null &&
                              station.mainPollutant !== undefined) ||
                            station.AQI === 0 ? (
                              <td className="text-center px-md-5 align-baseline">
                                {station.mainPollutant}
                              </td>
                            ) : (
                              <td></td>
                            )}
                          </>
                        ) : (
                          ""
                        )}

                        {/* o2 is o3 in api */}
                {/* {device === "OPSGA" ? (
                          <>
                            {station.o3 !== null && station.o3 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.o3).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>%Vol</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}
                          </>
                        ) : (
                          ""
                        )}

                        {station.co !== null && station.co !== undefined ? (
                          <td>
                            <p>
                              {Number(station.co).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.pm10 !== null &&
                        station.pm10 !== undefined &&
                        device === "OPSGA" ? (
                          <td>
                            <p>
                              {Number(station.pm10).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.o3 !== null && station.o3 !== undefined ? (
                          <td>
                            <p>
                              {Number(station.o3).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.no2 !== null && station.no2 !== undefined ? (
                          <td>
                            <p>
                              {Number(station.no2).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.so2 !== null && station.so2 !== undefined ? (
                          <td>
                            <p>
                              {Number(station.so2).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.flow !== null && station.flow !== undefined ? (
                          <td>
                            <p>
                              {Number(station.flow).toFixed(
                                device === "SAPA" ? 0 : 2
                              )}
                              <sub>ppb</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {device === "OSPL" &&
                        station.spl !== null &&
                        station.spl !== undefined ? (
                          <td>
                            <p>
                              <span>{Number(station.spl).toFixed(2)}</span>
                              <sub>dB</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {device !== "OPSGA" &&
                        device !== "OSPL" &&
                        device !== "BNZN" &&
                        station.pm25 !== null &&
                        station.pm25 !== undefined ? (
                          <td>
                            <p>
                              {Number(station.pm25).toFixed(
                                (device === "SAPA" &&
                                  station.device_id >= 131) ||
                                  (device === "OSPM" &&
                                    station.device_id >= 115)
                                  ? 0
                                  : 2
                              )}
                              <sub>
                                μg/m<sup>3</sup>
                              </sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {device !== "OPSGA" &&
                        device !== "OSPL" &&
                        device !== "BNZN" &&
                        station.pm10 !== null &&
                        station.pm10 !== undefined ? (
                          <td>
                            <p>
                              {Number(station.pm10).toFixed(
                                (device === "SAPA" &&
                                  station.device_id >= 131) ||
                                  (device === "OSPM" &&
                                    station.device_id >= 115)
                                  ? 0
                                  : 2
                              )}
                              <sub>
                                μg/m<sup>3</sup>
                              </sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {(device === "OSPL" ||
                          device === "ESPS" ||
                          device === "SAPA" ||
                          device === "SATA" ||
                          device === "OSPM") &&
                        station.temperature !== null &&
                        station.temperature !== undefined ? (
                          <td>
                            <p>
                              <sub>℃</sub>
                              {Number(station.temperature).toFixed(2)}
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {device === "OSPL" ||
                        device === "ESPS" ||
                        device === "SAPA" ||
                        device === "SATA" ||
                        (device === "OSPM" &&
                          station.humidity !== null &&
                          station.humidity !== undefined) ? (
                          <td>
                            <p>
                              <span>{Number(station.humidity).toFixed(2)}</span>
                              <sub>%RH</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.noise !== null &&
                        station.noise !== undefined ? (
                          <td>
                            <p>
                              <span>{Number(station.noise).toFixed(2)}</span>
                              <sub>dB</sub>
                            </p>
                          </td>
                        ) : (
                          ""
                        )}

                        {station.ccreated_datetime ? (
                          <td className="ss01" dir="ltr">
                            {convertToJalali(station.ccreated_datetime)}
                          </td>
                        ) : (
                          <td className="ss01" dir="ltr">
                            {convertToJalali(station.created_datetime)}
                          </td>
                        )}
                      </tr>
                    ) : (
                      ""
                    )
                  )}
                </tbody> */}
                <tbody>
                  {currentPageData.map((station) => {
                    const hasData =
                      station.pm10 ||
                      station.B ||
                      station.pm25 ||
                      station.no ||
                      station.co ||
                      station.created_datetime;

                    if (!hasData) return null;

                    return (
                      <tr key={station.created_datetime}>
                        {device === "OSPM" || device === "ESPS" ? (
                          <>
                            {station.AQI != null ? ( // Check for null or undefined
                              <td className="text-center px-md-3 align-baseline">
                                <AqiDisplay AQI={station.AQI} />
                              </td>
                            ) : null}

                            {station.mainPollutant != null ||
                            station.AQI === 0 ? ( // Combined condition
                              <td className="text-center px-md-5 align-baseline">
                                {station.mainPollutant}
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.pm25 !== null &&
                            station.pm25 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm25).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.pm10 !== null &&
                            station.pm10 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm10).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.temperature !== null &&
                            station.temperature !== undefined ? (
                              <td>
                                <p>
                                  <sub>℃</sub>

                                  {Number(station.temperature).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.humidity !== null &&
                            station.humidity !== undefined ? (
                              <td>
                                <p>
                                  <span>
                                    {Number(station.humidity).toFixed(2)}
                                  </span>
                                  <sub>%RH</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.ccreated_datetime ? (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.ccreated_datetime)}
                              </td>
                            ) : (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.created_datetime)}
                              </td>
                            )}
                          </>
                        ) : null}

                        {device === "SAPA" ? (
                          <>
                            {station.AQI != null ? ( // Check for null or undefined
                              <td className="text-center px-md-3 align-baseline">
                                <AqiDisplay AQI={station.AQI} />
                              </td>
                            ) : null}

                            {station.mainPollutant != null ||
                            station.AQI === 0 ? ( // Combined condition
                              <td className="text-center px-md-5 align-baseline">
                                {station.mainPollutant}
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.co !== null && station.co !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.co).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.o3 !== null && station.o3 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.o3).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.no2 !== null &&
                            station.no2 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.no2).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.so2 !== null &&
                            station.so2 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.so2).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.pm25 !== null &&
                            station.pm25 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm25).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.pm10 !== null &&
                            station.pm10 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm10).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.temperature !== null &&
                            station.temperature !== undefined ? (
                              <td>
                                <p>
                                  <sub>℃</sub>

                                  {Number(station.temperature).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.humidity !== null &&
                            station.humidity !== undefined ? (
                              <td>
                                <p>
                                  <span>
                                    {Number(station.humidity).toFixed(2)}
                                  </span>
                                  <sub>%RH</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.ccreated_datetime ? (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.ccreated_datetime)}
                              </td>
                            ) : (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.created_datetime)}
                              </td>
                            )}
                          </>
                        ) : null}

                        {device === "OSPL" ? (
                          <>
                            {/* spl is pm 10 in api */}
                            {station.pm10 !== null &&
                            station.pm10 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm10).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                  <sub>dB</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.temperature !== null &&
                            station.temperature !== undefined ? (
                              <td>
                                <p>
                                  <sub>℃</sub>

                                  {Number(station.temperature).toFixed(
                                    device === "SAPA" ? 0 : 2
                                  )}
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.humidity !== null &&
                            station.humidity !== undefined ? (
                              <td>
                                <p>
                                  <span>
                                    {Number(station.humidity).toFixed(2)}
                                  </span>
                                  <sub>%RH</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.ccreated_datetime ? (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.ccreated_datetime)}
                              </td>
                            ) : (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.created_datetime)}
                              </td>
                            )}
                          </>
                        ) : null}

                        {device === "OPSGA" ? (
                          <>
                            {/* o2 is o3 in api */}
                            {station.o3 !== null && station.o3 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.o3)}
                                  <sub>%Vol</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.co !== null && station.co !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.co).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {/* no is pm10 in api */}
                            {station.pm10 !== null &&
                            station.pm10 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm10)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.no2 !== null &&
                            station.no2 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.no2).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.so2 !== null &&
                            station.so2 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.so2).toFixed(2)}
                                  <sub>ppb</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {/* flow is pm25 in api */}
                            {station.pm25 !== null &&
                            station.pm25 !== undefined ? (
                              <td>
                                <p>
                                  {Number(station.pm25).toFixed(2)}
                                  <sub>m3/s</sub>
                                </p>
                              </td>
                            ) : (
                              <td>-</td>
                            )}

                            {station.ccreated_datetime ? (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.ccreated_datetime)}
                              </td>
                            ) : (
                              <td className="ss01" dir="ltr">
                                {convertToJalali(station.created_datetime)}
                              </td>
                            )}
                          </>
                        ) : null}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    );
  }
};

export default KitStationFullDataPaginated;
