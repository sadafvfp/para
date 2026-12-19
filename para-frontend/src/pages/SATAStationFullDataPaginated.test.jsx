import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { Provider } from "react-redux";
import { configureStore } from "@reduxjs/toolkit";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import SATAStationFullDataPaginated from "./SATAStationFullDataPaginated";
import WeatherStations from "../components/WeatherStations";
import useJWTInterceptors from "../authentication/useJWTInterceptors";

jest.mock("../authentication/useJWTInterceptors", () => ({
  get: jest.fn(),
}));

jest.mock("../components/CustomDateInputs", () => () => (
  <div data-testid="date-inputs" />
));

jest.mock("../components/PaginatedButtonToolbar", () => () => (
  <div data-testid="pagination" />
));

const createMockStore = (preloadedState) =>
  configureStore({
    reducer: {
      information: (state = preloadedState.information, action) => {
        if (action.type === "TEST_SET_INFO") {
          return action.payload;
        }
        return state;
      },
      login: (state = preloadedState.login) => state,
      weather: (state = preloadedState.weather || { weatherData: { SATA2: [] } }) =>
        state,
    },
  });

describe("SATAStationFullDataPaginated & WeatherStations navigation", () => {
  let container;
  let root;

  beforeAll(() => {
    global.IS_REACT_ACT_ENVIRONMENT = true;
  });

  beforeEach(() => {
    process.env.REACT_APP_BASE_URL = "https://back.para-payesh.com/kwz/";
    useJWTInterceptors.get.mockReset();
    useJWTInterceptors.get.mockResolvedValue({
      data: {
        count: 1,
        results: [
          {
            wind_speed: 3.2,
            wind_direction: 120,
            rain: 0,
            solar_radiation: 450,
            temperature: 22.5,
            humidity: 40,
            soil_temperature: 18,
            soil_moisture: 30,
            snow: 0,
            evaporation: 1.1,
            ccreated_datetime: "2026-12-16T10:00:00Z",
          },
        ],
      },
    });
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  test("clicking اطلاعات ایستگاه on WeatherStations requests real SATA2 device_id immediately and never undefined", async () => {
    const store = createMockStore({
      login: { accessToken: "tok", isCompany: true },
      information: {
        informationLoading: false,
        informationError: null,
        informationData: [
          {
            device: "SATA2",
            device_id: 205,
            slug: "ایستگاه-تست-تهران",
            province: "تهران",
            city: "تهران",
            stationName: "ایستگاه تست",
            is_test: false,
          },
        ],
      },
      weather: {
        weatherLoading: false,
        weatherError: "",
        weatherData: {
          SATA2: [
            {
              device_id: 205,
              ccreated_datetime: "2026-12-16T10:00:00Z",
            },
          ],
        },
      },
    });

    await act(async () => {
      root.render(
        <Provider store={store}>
          <MemoryRouter initialEntries={["/weather"]}>
            <Routes>
              <Route path="/weather" element={<WeatherStations />} />
              <Route
                path="/SATA-history/:theRouteUrl"
                element={<SATAStationFullDataPaginated />}
              />
            </Routes>
          </MemoryRouter>
        </Provider>
      );
    });

    const btn = container.querySelector("button");
    expect(btn.textContent).toContain("اطلاعات ایستگاه");

    await act(async () => {
      btn.click();
    });

    expect(useJWTInterceptors.get).toHaveBeenCalledTimes(1);
    const requestedUrl = useJWTInterceptors.get.mock.calls[0][0];
    expect(requestedUrl).toContain(
      "https://back.para-payesh.com/kwz/history/SATA2/205/0?"
    );
    expect(requestedUrl).not.toContain("undefined");
  });

  test("direct URL load waits for async informationData and never requests /SATA2/undefined/0", async () => {
    const store = createMockStore({
      login: { accessToken: "tok", isCompany: true },
      information: {
        informationLoading: true,
        informationError: null,
        informationData: [],
      },
    });

    await act(async () => {
      root.render(
        <Provider store={store}>
          <MemoryRouter initialEntries={["/SATA-history/ایستگاه-تست-تهران"]}>
            <Routes>
              <Route
                path="/SATA-history/:theRouteUrl"
                element={<SATAStationFullDataPaginated />}
              />
            </Routes>
          </MemoryRouter>
        </Provider>
      );
    });

    expect(useJWTInterceptors.get).not.toHaveBeenCalled();

    await act(async () => {
      store.dispatch({
        type: "TEST_SET_INFO",
        payload: {
          informationLoading: false,
          informationError: null,
          informationData: [
            {
              device: "SATA2",
              device_id: 309,
              slug: "ایستگاه-تست-تهران",
            },
          ],
        },
      });
    });

    expect(useJWTInterceptors.get).toHaveBeenCalledTimes(1);
    const requestedUrl = useJWTInterceptors.get.mock.calls[0][0];
    expect(requestedUrl).toContain(
      "https://back.para-payesh.com/kwz/history/SATA2/309/0?"
    );
    expect(requestedUrl).not.toContain("undefined");
  });

  test("navigation state device_id works even when informationData is temporarily empty", async () => {
    const store = createMockStore({
      login: { accessToken: "tok", isCompany: true },
      information: {
        informationLoading: true,
        informationError: null,
        informationData: [],
      },
    });

    await act(async () => {
      root.render(
        <Provider store={store}>
          <MemoryRouter
            initialEntries={[
              {
                pathname: "/SATA-history/ایستگاه-تست-تهران",
                state: { device_id: 412, device: "SATA2" },
              },
            ]}
          >
            <Routes>
              <Route
                path="/SATA-history/:theRouteUrl"
                element={<SATAStationFullDataPaginated />}
              />
            </Routes>
          </MemoryRouter>
        </Provider>
      );
    });

    expect(useJWTInterceptors.get).toHaveBeenCalledTimes(1);
    const requestedUrl = useJWTInterceptors.get.mock.calls[0][0];
    expect(requestedUrl).toContain(
      "https://back.para-payesh.com/kwz/history/SATA2/412/0?"
    );
    expect(requestedUrl).not.toContain("undefined");
  });

  test("works for non-company logged-in users (isCompany=false)", async () => {
    const store = createMockStore({
      login: { accessToken: "tok", isCompany: false },
      information: {
        informationLoading: false,
        informationError: null,
        informationData: [
          {
            device: "SATA2",
            device_id: 103,
            slug: "تربت-حیدریه-تربت-حیدریه-خراسان-رضوی",
            province: "خراسان رضوی",
            city: "تربت حیدریه",
            stationName: "تربت حیدریه",
            is_test: false,
          },
        ],
      },
      weather: {
        weatherLoading: false,
        weatherError: "",
        weatherData: {
          SATA2: [
            {
              device_id: 103,
              ccreated_datetime: "2026-12-16T10:00:00Z",
            },
          ],
        },
      },
    });

    await act(async () => {
      root.render(
        <Provider store={store}>
          <MemoryRouter initialEntries={["/weather"]}>
            <Routes>
              <Route path="/weather" element={<WeatherStations />} />
              <Route
                path="/SATA-history/:theRouteUrl"
                element={<SATAStationFullDataPaginated />}
              />
            </Routes>
          </MemoryRouter>
        </Provider>
      );
    });

    const btn = container.querySelector("button");
    expect(btn.textContent).toContain("اطلاعات ایستگاه");

    await act(async () => {
      btn.click();
    });

    expect(useJWTInterceptors.get).toHaveBeenCalledTimes(1);
    const requestedUrl = useJWTInterceptors.get.mock.calls[0][0];
    expect(requestedUrl).toContain(
      "https://back.para-payesh.com/kwz/history/SATA2/103/0?"
    );
    expect(requestedUrl).not.toContain("undefined");
    expect(container.querySelector("#sensorTable")).not.toBeNull();
  });
});
