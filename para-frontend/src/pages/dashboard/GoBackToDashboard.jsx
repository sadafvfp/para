import React from "react";
import { RiArrowGoBackFill } from "react-icons/ri";

const GoBackToDashboard = () => {
  return (
    <nav
      className="navbar navbar-expand-lg navbar-secondary bg-secondary border-bottom border-2 border-dark px-5 justify-content-end "
      style={{ height: "10vh" }}
    >
      <a className="link-light text-decoration-none" href="/dashboard">
        <RiArrowGoBackFill className="mx-2" />
        بازگشت به داشبورد
      </a>
    </nav>
  );
};

export default GoBackToDashboard;
