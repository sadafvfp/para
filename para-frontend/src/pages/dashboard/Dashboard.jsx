import React from "react";
import "bootstrap/dist/css/bootstrap.min.css";

function Dashboard() {
  return (
    <div className="container-fluid bg-white">
      <div className="row">
        {/* Sidebar */}
        <nav className="col-md-2 d-none d-md-block bg-white sidebar vh-100 py-4 border-end border-primary">
          <div className="sidebar-sticky">
            <h5 className="text-primary text-center">Dashboard</h5>
            <ul className="nav flex-column ">
              <li className="nav-item">
                <a
                  className="nav-link btn btn-primary text-black my-1"
                  href="#"
                >
                  Home
                </a>
              </li>
              <li className="nav-item">
                <a
                  className="nav-link btn btn-primary text-black my-1"
                  href="#"
                >
                  Profile
                </a>
              </li>
              <li className="nav-item">
                <a
                  className="nav-link btn btn-primary text-black my-1"
                  href="#"
                >
                  Settings
                </a>
              </li>
            </ul>
          </div>
        </nav>

        {/* Main Content */}
        <main className="col-md-9 ml-sm-auto col-lg-10 px-md-4">
          <div className="d-flex justify-content-between flex-wrap flex-md-nowrap align-items-center pt-3 pb-2 mb-3 border-bottom">
            <h1 className="h2">Welcome to the Dashboard</h1>
          </div>

          <div className="row">
            <div className="col-md-4">
              <div className="card border-primary mb-3">
                <div className="card-header bg-primary text-white">Card 1</div>
                <div className="card-body">
                  <h5 className="card-title">Primary Card</h5>
                  <p className="card-text">
                    Some quick example text to build on the card title.
                  </p>
                </div>
              </div>
            </div>

            <div className="col-md-4">
              <div className="card border-primary mb-3">
                <div className="card-header bg-primary text-white">Card 2</div>
                <div className="card-body">
                  <h5 className="card-title">Primary Card</h5>
                  <p className="card-text">
                    Some quick example text to build on the card title.
                  </p>
                </div>
              </div>
            </div>

            <div className="col-md-4">
              <div className="card border-primary mb-3">
                <div className="card-header bg-primary text-white">Card 3</div>
                <div className="card-body">
                  <h5 className="card-title">Primary Card</h5>
                  <p className="card-text">
                    Some quick example text to build on the card title.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}

export default Dashboard;
