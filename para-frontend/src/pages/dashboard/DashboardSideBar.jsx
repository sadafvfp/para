import React from "react";
import { Nav, NavItem, NavLink, Dropdown, NavDropdown } from "react-bootstrap";
import { FaDatabase, FaUserCircle } from "react-icons/fa";
import { RiInformation2Fill } from "react-icons/ri";
import { PiReadCvLogoFill } from "react-icons/pi";
import { useNavigate } from "react-router-dom";

function BrandExample() {
  const navigate = useNavigate();

  const handleToggleClick = (url) => (event) => {
    event.preventDefault();
    navigate(url);
  };

  return (
    <div
      className="d-none d-md-flex flex-column justify-content-center bg-dark"
      style={{ minHeight: "90vh" }}
    >
      <Nav variant="tabs" className="flex-column bg-dark border-0">
        <Dropdown as={NavItem} drop="start" dir="ltr" className="dropdown">
          <Dropdown.Toggle
            as={NavLink}
            href="/Dashboard/Data"
            className="text-light bg-dark dashboardLink"
            onClick={handleToggleClick("/Dashboard/Data")}
          >
            داده های دستگاه ها
            <FaDatabase className="text-large" />
          </Dropdown.Toggle>
          <Dropdown.Menu className="text-start dropdown-menu" variant="dark">
            <Dropdown as={NavItem} drop="start">
              <Dropdown.Toggle
                as={NavLink}
                className="link-light border-0"
                style={{ backgroundColor: "#343a40" }}
              >
                دستگاه های پایش هوای محیطی
              </Dropdown.Toggle>
              <Dropdown.Menu variant="dark">
                <NavDropdown.Item
                  className="link-light text-end"
                  eventKey="4.1.2"
                >
                  SAPA دستگاه های
                </NavDropdown.Item>
                <NavDropdown.Divider />
                <NavDropdown.Item
                  className="link-light text-end"
                  eventKey="4.1.3"
                >
                  OSPM دستگاه های
                </NavDropdown.Item>
                <NavDropdown.Divider />
                <NavDropdown.Item
                  className="link-light text-end"
                  eventKey="4.1.3"
                >
                  ESPS دستگاه های
                </NavDropdown.Item>
                <NavDropdown.Divider />
                <NavDropdown.Item
                  className="link-light text-end"
                  eventKey="4.1.3"
                >
                  SATA دستگاه های
                </NavDropdown.Item>
              </Dropdown.Menu>
            </Dropdown>
            <NavDropdown.Divider />
            <NavDropdown.Item className="link-light text-end" eventKey="4.2">
              دستگاه های صوت سنج
            </NavDropdown.Item>
            <NavDropdown.Divider />
            <NavDropdown.Item className="link-light text-end" eventKey="4.3">
              دستگاه های پایش دودکش
            </NavDropdown.Item>
            <NavDropdown.Divider />
            <NavDropdown.Item className="link-light text-end" eventKey="4.2">
              TEST دستگاه های
            </NavDropdown.Item>
          </Dropdown.Menu>
        </Dropdown>

        <Nav.Item className="my-4 justify-content-start">
          <Nav.Link
            href="dashboard/information"
            className="text-light bg-dark dashboardLink text-end"
            eventKey="link-1"
          >
            <RiInformation2Fill className="text-large text-light bg-dark dashboardLink" />
            مشخصات دستگاه ها
          </Nav.Link>
        </Nav.Item>
        <Nav.Item className="my-4 justify-content-start">
          <Nav.Link
            className="text-light bg-dark dashboardLink text-end"
            eventKey="link-2"
            href="dashboard/users"
          >
            <FaUserCircle className="text-large text-light bg-dark dashboardLink" />
            اطلاعات کاربران
          </Nav.Link>
        </Nav.Item>
        <Nav.Item className="my-4 justify-content-start">
          <Nav.Link
            className="text-light bg-dark dashboardLink text-end"
            eventKey="link-3"
            href="dashboard/log"
          >
            <PiReadCvLogoFill className="text-large text-light" />
            لاگ
          </Nav.Link>
        </Nav.Item>
      </Nav>
    </div>
  );
}

export default BrandExample;
