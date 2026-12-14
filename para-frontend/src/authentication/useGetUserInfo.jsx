import { useState, useEffect } from "react";
import axios from "axios";
import { useSelector, useDispatch } from "react-redux";
import { logoutUser, getUserInfo } from "../store/login";

const useGetUserInfo = () => {
  const dispatch = useDispatch();
  const userName = useSelector((state) => state.login.userName);
  const isLoggedIn = useSelector((state) => state.login.isLoggedIn);
  const accessToken = useSelector((state) => state.login.accessToken);

  useEffect(() => {
    if (isLoggedIn === "true" && !userName) {
      dispatch(getUserInfo(isLoggedIn));
    } else {
      dispatch(logoutUser());
    }
  }, [isLoggedIn, userName]);
};

export default useGetUserInfo;
