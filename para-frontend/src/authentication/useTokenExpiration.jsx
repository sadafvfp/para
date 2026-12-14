import React from "react";
import { useSelector } from "react-redux";

// Custom hook to get login state
const useLoginState = () => {
  const login = useSelector((state) => state.login);
  return {
    accessToken: login.accessToken,
    refreshToken: login.refreshToken,
    accessExpiration: login.accessExpiration,
    refreshExpiration: login.refreshExpiration,
    accessLoading: login.accessLoading,
    accessError: login.accessError,
    refreshLoading: login.refreshLoading,
    refreshError: login.refreshError,
  };
};

// Functions to check token expiration
const useTokenExpiration = () => {
  const { accessExpiration, refreshExpiration } = useLoginState();

  const checkAccessIsExpired = () => {
    const dateOfNow = new Date();
    const numberOfDateOfNow = dateOfNow.getTime();
    return parseInt(accessExpiration, 10) <= numberOfDateOfNow;
  };

  const checkRefreshIsExpired = () => {
    const dateOfNow = new Date();
    const numberOfDateOfNow = dateOfNow.getTime();
    return parseInt(refreshExpiration, 10) <= numberOfDateOfNow;
  };

  return { checkAccessIsExpired, checkRefreshIsExpired };
};

export { useTokenExpiration };
