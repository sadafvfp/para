import { createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import axios from "axios";

const loginUrl = `${process.env.REACT_APP_BASE_URL}token/`;
const tokenDuration = 180 * 60 * 1000;

// Load authentication state from localStorage on page load
const initialState = {
  access: null,
  refresh: null,
  isCompany: null,
  loading: false,
  error: null,
  userName: null,
  expirationTime: null,
};

export const authenticateUser = createAsyncThunk(
  "login/authenticateUser",
  async (credentials, { rejectWithValue }) => {
    try {
      const response = await axios.post("http://192.168.1.12:8500/ess/token/", {
        username: credentials.username,
        password: credentials.password,
      });

      if (response.data) {
        return response.data;
      } else {
        throw new Error("Authentication failed");
      }
    } catch (error) {
      return rejectWithValue(
        error.response ? error.response.data : error.message
      );
    }
  }
);

const testLoginSlice = createSlice({
  name: "login",
  initialState,
  reducers: {
    logoutUser: (state) => {
      state.access = null;
      state.refresh = null;
      state.isCompany = false;
      state.userName = "";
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
        state.access = action.payload.access;
        state.userName = action.payload.user;
        state.expirationTime = Date.now() + tokenDuration;
      })
      .addCase(authenticateUser.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
      });
  },
});
export const { logoutUser, setUserName } = testLoginSlice.actions;
export default testLoginSlice.reducer;
