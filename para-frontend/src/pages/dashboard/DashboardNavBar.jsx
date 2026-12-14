import React from "react";
import { Navbar, Nav } from "react-bootstrap";
import { RiLogoutCircleRLine } from "react-icons/ri";
import { useSelector } from "react-redux";

const DashboardNavBar = ({ userName, isSuperAdmin }) => {
  return (
    <Navbar
      collapseOnSelect
      expand="lg"
      className="navbar-secondary bg-secondary border-bottom border-2 border-dark px-5"
      style={{ height: "10vh" }}
    >
      <Navbar.Brand href="/" className="link-light text-decoration-none mx-2">
        مشاهده سایت
      </Navbar.Brand>
      <Navbar.Toggle aria-controls="navbarSupportedContent" />
      <Navbar.Collapse
        id="navbarSupportedContent"
        className="justify-content-end mx-2"
      >
        <Nav className="align-items-center">
          <Nav.Item className="text-light mx-2">
            <span className="bold">{userName},</span> خوش آمدید
          </Nav.Item>
          <Nav.Link href="#" className="link-light mx-2">
            تغییر پسورد
          </Nav.Link>
          <Nav.Link
            href="#"
            className="link-light bold text-large"
            onClick={() => isSuperAdmin()}
          >
            <RiLogoutCircleRLine />
          </Nav.Link>
        </Nav>
      </Navbar.Collapse>
    </Navbar>
  );
};

export default DashboardNavBar;
