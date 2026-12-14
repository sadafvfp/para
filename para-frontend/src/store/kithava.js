import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import axios from "axios";

let apiUrl = `${process.env.REACT_APP_BASE_URL}test_3mintes`;

// Fetch stations, now accepting tokenStr as an argument
export const fetchKitStations = createAsyncThunk(
  "kitStations/fetchKitStations",
  async (tokenStr) => {
    try {
      const response = await axios.get(apiUrl, {
        headers: { Authorization: `Bearer ${tokenStr}` },
      });

      return response.data;
    } catch (error) {
      throw error;
    }
  }
);

const stationsSlice = createSlice({
  name: "kitStations",
  initialState: {
    testLoading: true,
    testData: {
      Kit: [],
    },
    testError: "",
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchKitStations.pending, (state) => {
        state.testLoading = true;
      })
      .addCase(fetchKitStations.fulfilled, (state, action) => {
        state.testLoading = false;
        state.testData = {
          ...state.testData,
          ...action.payload,
        };
        state.testError = "";
      })
      .addCase(fetchKitStations.rejected, (state, action) => {
        state.testLoading = false;
        state.testData = {
          Kit: [],
        };
        state.testError = action.error.message;
      });
  },
});

export default stationsSlice.reducer;
