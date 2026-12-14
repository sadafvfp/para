import React, { useRef, useState, useEffect } from "react";
import LoginPhoto from "../../assets/images/پارا.png";
import { useNavigate } from "react-router-dom";
import { FaEye, FaEyeSlash } from "react-icons/fa";
import { useDispatch, useSelector } from "react-redux";
import { getRefreshToken } from "../../store/login";

const DashboardLogin = () => {
  const passwordRef = useRef(null);
  const usernameRef = useRef(null);
  const [passwordShown, setPasswordShown] = useState(false);
  const dispatch = useDispatch();
  const { isLoading, isLoggedin, error } = useSelector((state) => state.login);

  const handleSubmit = (event) => {
    event.preventDefault();
    const username = usernameRef.current.value;
    const password = passwordRef.current.value;
    dispatch(getRefreshToken({ username, password }));
  };

  const togglePasswordVisibility = () => {
    setPasswordShown(!passwordShown);
  };

  return (
    <div className="container my-md-5">
      <div className="row my-md-5">
        <div className="col-md-6 offset-md-3 mx-auto my-md-5">
          <div className="card my-5">
            <form
              className="card-body cardbody-color p-lg-5"
              onSubmit={handleSubmit}
            >
              <div className="text-center">
                <img
                  src={LoginPhoto}
                  className="img-fluid profile-image-pic img-thumbnail border-0 my-3"
                  width="200px"
                  alt="profile"
                />
              </div>

              {error && (
                <div className="mx-auto mb-5">
                  <h6 className="text-danger">* {error}</h6>
                </div>
              )}

              <div className="mb-4">
                <input
                  ref={usernameRef}
                  type="text"
                  className="form-control"
                  id="Username"
                  placeholder="نام کاربری"
                />
              </div>

              <div
                className="input-group mb-4"
                style={{ position: "relative" }}
              >
                <input
                  ref={passwordRef}
                  type={passwordShown ? "text" : "password"}
                  className="form-control"
                  id="password"
                  placeholder="رمز عبور"
                />
                <div
                  className="input-group-append"
                  style={{
                    position: "absolute",
                    left: "0",
                    top: "0",
                    height: "100%",
                    display: "flex",
                    alignItems: "center",
                  }}
                >
                  <span
                    className="input-group-text"
                    style={{ background: "none", border: "none" }}
                  >
                    {passwordShown ? (
                      <FaEyeSlash
                        onClick={togglePasswordVisibility}
                        style={{ cursor: "pointer" }}
                      />
                    ) : (
                      <FaEye
                        onClick={togglePasswordVisibility}
                        style={{ cursor: "pointer" }}
                      />
                    )}
                  </span>
                </div>
              </div>

              <div className="text-center">
                <button
                  type="submit"
                  className="btn btn-success py-2 px-4 mb-5"
                  disabled={isLoading}
                >
                  {isLoading ? "Logging in..." : "ورود"}
                </button>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
};

export default DashboardLogin;
