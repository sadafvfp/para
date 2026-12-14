import React, { useEffect, useState } from "react";
import Cookies from "js-cookie";
import axios from "axios";

const Testcsrf = () => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [loginSuccessful, setLoginSuccessful] = useState(false);
  const [csrfToken, setCsrfToken] = useState(null);
  const [csrfTokenAfterLogin, setCsrfTokenAfterLogin] = useState(null);
  const csrfAPI = `${process.env.REACT_APP_TEST_URL}csrf-ensure/`;
  const loginAPI = `${process.env.REACT_APP_TEST_URL}login/`;
  const frontAPI = `${process.env.REACT_APP_TEST_URL}front/`;
  const logoutAPI = `${process.env.REACT_APP_TEST_URL}logout/`;

  // Function to fetch the CSRF token and set it in state

  const setCsrfCookie = async () => {
    try {
      const response = await axios.get(csrfAPI, {
        withCredentials: true, // Ensure cookies are sent and received
      });

      if (response.status === 200) {
        // Log cookies to verify they are set
        console.log("Document Cookies after request:", document.cookie);

        // Parse and extract CSRF token from cookies
        const cookies = document.cookie.split(";");
        let token = null;

        cookies.forEach((cookie) => {
          const [name, value] = cookie.split("=").map((c) => c.trim());
          if (name === "csrftoken") {
            token = value;
          }
        });

        if (token) {
          setCsrfToken(token); // Set CSRF token in state
        } else {
          console.log("CSRF cookie not found");
        }
      } else {
        console.log("Failed to fetch CSRF token");
      }
    } catch (error) {
      console.error("Error fetching CSRF token:", error);
    }
  };

  const removeCsrfCookie = () => {
    try {
      setCsrfToken(null);
      setCsrfTokenAfterLogin(null);
      // Set the cookie with a past expiration date to remove it
      document.cookie =
        "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;";
      console.log("CSRF cookie removed");
    } catch (error) {
      console.error("Error removing CSRF cookie:", error);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);

    try {
      // Perform the login request using axios.post
      const response = await axios.post(
        loginAPI,
        {
          username: username,
          password: password,
        },
        {
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken, // Include the CSRF token in the headers
          },
          withCredentials: true, // Ensure cookies are sent
        }
      );

      // Axios does not use `response.ok`, so we check response status directly
      if (response.status === 200) {
        const data = response.data;
        console.log(data);

        // Log cookies after login to verify they are set
        console.log("Document Cookies after login:", document.cookie);

        // Parse and extract the CSRF token from cookies
        const cookies = document.cookie.split(";");
        let token = null;

        cookies.forEach((cookie) => {
          const [name, value] = cookie.split("=").map((c) => c.trim());
          if (name === "csrftoken") {
            token = value;
          }
        });

        if (token) {
          // Set the new CSRF token after login
          setCsrfTokenAfterLogin(token);
          setLoginSuccessful(true);
        } else {
          console.log("CSRF cookie after login not found");
        }
      } else {
        // Handle non-200 status codes here
        console.log("Failed to log in");
      }
    } catch (error) {
      // Handle errors during login
      setLoginSuccessful(false);
      setError("Error logging in: " + error.message);
      console.error("Error logging in:", error);
    }
  };

  const frontPost = async (e) => {
    e.preventDefault();
    setError(null); // Reset error state at the start

    try {
      console.log("Starting POST request to frontAPI");
      console.log("Using CSRF Token:", csrfTokenAfterLogin);
      console.log("Username:", username);

      // Perform the POST request
      const response = await axios.post(
        frontAPI,
        {
          name: username, // Assuming 'name' is expected by the backend
        },
        {
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfTokenAfterLogin, // Include the CSRF token in the headers
          },
          withCredentials: true, // Ensure credentials (cookies) are sent
          xsrfCookieName: "csrftoken", // Assuming the CSRF token is stored in this cookie
          xsrfHeaderName: "X-CSRFToken", // Assuming the backend expects this header name
        }
      );

      // Handle the response
      console.log("Response status:", response.status);
      console.log("Response data:", response.data);

      if (response.status === 200) {
        console.log("POST request successful");
        setLoginSuccessful(true);
        const data = response.data;
        console.log("Response data:", data);
      } else {
        handleErrorResponse(response); // Handle errors based on status code
      }
    } catch (err) {
      handleError(err); // Separate error handler for catch block
    }
  };

  // Separate function to handle API errors
  const handleErrorResponse = (response) => {
    const errorData = response.data;
    console.log("Error data:", errorData);
    setLoginSuccessful(false);

    // Provide a user-friendly error message
    const errorMessage =
      errorData.detail || "An unknown error occurred during the POST request.";
    setError("Error Posting: " + errorMessage);
  };

  // Separate function to handle errors in the catch block
  const handleError = (err) => {
    console.error("Error during POST request:", err.message);

    // Log more detailed error information if available
    if (err.response) {
      console.error("Error response:", err.response);
      const { status, data } = err.response;
      console.error("Response status:", status);
      console.error("Response data:", data);
      setError(`Error ${status}: ${data.detail || err.message}`);
    } else {
      console.error("Error details:", err);
      setError("Error Posting: " + err.message);
    }

    setLoginSuccessful(false);
  };

  const frontGet = async () => {
    try {
      const response = await axios.get(frontAPI, {
        headers: { "X-CSRFToken": csrfTokenAfterLogin },
        withCredentials: true, // Ensure cookies are sent and received
      });

      if (response.status === 200) {
        console.log(response);
      }
    } catch (error) {
      console.error("Error fetching CSRF token:", error);
    }
  };

  const logoutUser = async (e) => {
    e.preventDefault();
    setError(null);
    try {
      const response = await fetch(logoutAPI, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfTokenAfterLogin, // Include the CSRF token in the headers
        },
        withCredentials: true, // Ensure cookies are sent and received
        body: JSON.stringify({}),
      });

      if (response.status === 200) {
        const data = await response.json();
      } else {
        const errorData = await response.json();
        setLoginSuccessful(false);
        setError("Error Posting " + errorData.detail || "Unknown error");
      }
    } catch (err) {
      setLoginSuccessful(false);
      setError("Error Posting: " + err.message);
    }
  };

  useEffect(() => {}, [csrfToken, csrfTokenAfterLogin, loginSuccessful]);

  return (
    <div className="container py-5 my-5">
      <div className="row justify-content-center">
        <div className="col-md-6">
          <div className="form-group">
            <button onClick={setCsrfCookie}>Set CSRF Token</button>
          </div>
          <div className="form-group">
            <button onClick={removeCsrfCookie}>remove CSRF Token</button>
          </div>
        </div>
      </div>

      <div className="row py-5 my-5 justify-content-center">
        <div className="col-md-6 my-5">
          <div className="card">
            <div className="card-body">
              <h3 className="card-title text-center">Login</h3>
              {/* {error && <div className="alert alert-danger">{error}</div>} */}
              <form onSubmit={handleSubmit}>
                <div className="form-group mb-3">
                  <label htmlFor="username">Username</label>
                  <input
                    type="text"
                    className="form-control"
                    id="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    required
                  />
                </div>
                <div className="form-group mb-3">
                  <label htmlFor="password">Password</label>
                  <input
                    type="password"
                    className="form-control"
                    id="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary w-100">
                  Login
                </button>
              </form>
            </div>
            <div dir="ltr" className="m-5">
              CSRF Token: {csrfToken || "Not set yet"}
            </div>{" "}
            <div dir="ltr" className="m-5">
              CSRF Token After Login: {csrfTokenAfterLogin || "Not set yet"}
            </div>
          </div>
        </div>
      </div>

      <div className="row justify-content-center">
        <div className="col-md-6">
          <div className="form-group">
            <button onClick={frontGet}>get request to front url</button>
          </div>
          <div className="form-group">
            <button onClick={frontPost}>post request to front url</button>
          </div>
          <div className="form-group">
            <button onClick={logoutUser}>Log Out</button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Testcsrf;
