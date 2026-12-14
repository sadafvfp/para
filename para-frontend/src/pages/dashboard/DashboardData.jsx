import React from "react";
import offline from "../../assets/images/offline.png";
import test from "../../assets/images/test.png";
import opm from "../../assets/images/opm.png";
import aqiIcon from "../../assets/images/aqi-icon.png";
import soundIcon from "../../assets/images/soundIcon.png";
import chimney from "../../assets/images/chimney-icon.png";
import GoBackToDashboard from "./GoBackToDashboard";

const DashboardData = () => {
  return (
    <div className="bg-light" style={{ minHeight: "100vh" }}>
      <GoBackToDashboard />
      <div className="row text-bg-light px-2 mt-4">
        <div className="col-md-6">
          <a href="Data/Offline" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={offline}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">دستگاه های آفلاین</h5>
              </div>
            </div>
          </a>
        </div>
        <div className="col-md-6">
          <a href="Data/Test" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={test}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">دستگاه های تست</h5>
              </div>
            </div>
          </a>
        </div>
      </div>

      <div className="row text-bg-light px-2 my-4">
        <div className="col-md-6">
          <a href="Data/OPM" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={opm}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">دستگاه های OPM</h5>
              </div>
            </div>
          </a>
        </div>
        <div className="col-md-6">
          <a href="Data/Air" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={aqiIcon}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">
                  دستگاه های پایش کیفی هوای محیط
                </h5>
              </div>
            </div>
          </a>
        </div>
      </div>

      <div className="row text-bg-light px-2 mb-4">
        <div className="col-md-6">
          <a href="Data/Sound" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={soundIcon}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">دستگاه های صوت سنج</h5>
              </div>
            </div>
          </a>
        </div>
        <div className="col-md-6">
          <a href="Data/Stack" className=" text-decoration-none">
            <div className="card my-1 text-center">
              <div className="card-body">
                <img
                  style={{ width: "auto", height: 125 }}
                  className="card-img-top mx-auto"
                  src={chimney}
                  alt="Card image cap"
                />
                <h5 className="card-title dashboardLink">
                  دستگاه های پایش دودکش ها
                </h5>
              </div>
            </div>
          </a>
        </div>
      </div>

      {/* <div className="row">
        <table className="table table-responsive table-warning table-striped table-responsive overflow-scroll text-center border border-2 border-black rounded-2">
          <thead>
            <tr>
              <th>SAPA</th>
              <th>OSPM</th>
              <th>ESPS</th>
              <th>SATA</th>
              <th>OSPL</th>
              <th>OPSGA</th>
              <th>OPEDA</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
            </tr>{" "}
            <tr>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
            </tr>{" "}
            <tr>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
            </tr>{" "}
            <tr>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
              <td>1</td>
            </tr>
          </tbody>
        </table>
      </div> */}
    </div>
  );
};

export default DashboardData;
