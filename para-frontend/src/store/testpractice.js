import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import axios from "axios";

const tokenDuration = 180 * 60 * 1000;

// Load authentication state from localStorage on page load
const initialState = {
  access: localStorage.getItem("access") || false,
  refresh: localStorage.getItem("refresh") || false,
  isCompany: localStorage.getItem("isCompany") || false,
  loading: false,
  error: null,
  userName: localStorage.getItem("userName") || "",
  expirationTime: null,
  defaultToken: process.env.REACT_APP_API_TOKEN,
  defaultApiString: process.env.REACT_APP_BASE_URL,
};

export const authenticateUser = createAsyncThunk(
  "login/authenticateUser",
  async (credentials, { rejectWithValue }) => {
    try {
      const response = await axios.post(
        "http://192.168.1.12:8000/aqs/post_sapa",
        {
          name: credentials.name,
          pm10: credentials.pm10,
          temp: credentials.temp,
          no2: credentials.no2,
          hum: credentials.hum,
        }
      );

      if (response.data) {
        return response.data;
      } else {
        throw new Error("Authentication failed");
      }
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

const loginSlice = createSlice({
  name: "login",
  initialState,
  reducers: {
    logoutUser: (state) => {
      state.access = false;
      state.isCompany = false;
      state.userName = "";
      localStorage.removeItem("access");
      localStorage.removeItem("isCompany");
      localStorage.removeItem("userName");
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(authenticateUser.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(authenticateUser.fulfilled, (state, action) => {
        state.loading = false;
        state.isCompany = action.payload.isCompany;
        localStorage.setItem("isCompany", action.payload.isCompany.toString());
        state.access = action.payload.access;
        localStorage.setItem("access", action.payload.access.toString());
        state.userName = action.payload.user;
        localStorage.setItem("userName", action.payload.user.toString());
        const expirationTime = Date.now() + tokenDuration;
      })
      .addCase(authenticateUser.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
      });
  },
});
export const { logoutUser, setUserName } = loginSlice.actions;
export default loginSlice.reducer;
