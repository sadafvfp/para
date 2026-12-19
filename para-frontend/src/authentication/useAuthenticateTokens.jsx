import { useState, useEffect } from "react";
import axios from "axios";
import { useSelector, useDispatch } from "react-redux";
import {
  getRefreshToken,
  getAccessToken,
  getUserInfo,
  logoutUser,
} from "../store/login";

const useAuthenticateTokens = () => {
  const dispatch = useDispatch();
  const isLoggedIn = useSelector((state) => state.login.isLoggedIn);
  const accessExpiration = useSelector((state) => state.login.accessExpiration);
  const refreshExpiration = useSelector(
    (state) => state.login.refreshExpiration
  );
  const refreshToken = useSelector((state) => state.login.refreshToken);
  const accessToken = useSelector((state) => state.login.accessToken);
  const accessLoading = useSelector((state) => state.login.accessLoading);
  const refreshLoading = useSelector((state) => state.login.refreshLoading);

  useEffect(() => {
    const dateOfNow = new Date();
    const timestampOfNow = dateOfNow.getTime();
    const accessExp = Number(accessExpiration);
    const refreshExp = Number(refreshExpiration);

    if (isLoggedIn === "true" && refreshToken && accessToken) {
      if (refreshExp && timestampOfNow > refreshExp) {
        dispatch(logoutUser());
      } else if (
        !accessLoading &&
        accessExp &&
        refreshExp &&
        timestampOfNow > accessExp &&
        timestampOfNow < refreshExp
      ) {
        dispatch(getAccessToken());
      }
    } else if (accessToken || refreshToken || isLoggedIn) {
      dispatch(logoutUser());
    }
  }, [
    dispatch,
    isLoggedIn,
    accessExpiration,
    refreshExpiration,
    refreshToken,
    accessToken,
    accessLoading,
    refreshLoading,
  ]);
};

export default useAuthenticateTokens;
