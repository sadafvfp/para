import React from "react";
import GoBackToDashboard from "./GoBackToDashboard";

const DashboardUsers = () => {
  return (
    <div
      className="container-fluid g-0 bg-light"
      style={{ minHeight: "100vh" }}
    >
      <GoBackToDashboard />
      <div className="row mt-5 px-5">
        <div className="input-group px-3 justify-content-end" dir="ltr">
          <input
            className=" form-control"
            type="text"
            id="searchBar"
            placeholder="جستجوی کلیدواژه"
            style={{ maxWidth: 400 }}
          />
          <button type="submit" className="btn btn-info">
            جستجو
          </button>
        </div>
        <div className="row">
          <div className="col-md-9 px-3 my-1">
            <table className="table table-responsive table-info table-striped table-responsive overflow-scroll text-center border border-2 border-black rounded-2">
              <thead>
                <tr>
                  <th></th>
                  <th>نام</th>
                  <th>نام خانوادگی</th>
                  <th>نام کاربری</th>
                  <th>استان</th>
                </tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
          <div className="col-md-3 px-3 my-1 border border-1 border-dark rounded-1 pb-5">
            <h5 className="text-center my-5">مرتب سازی بر اساس</h5>
            <h6 className="dashboardLink my-4">حروف الفبا</h6>
            <h6 className="dashboardLink my-4">نام کاربری</h6>
            <h6 className="dashboardLink my-4">نام استان</h6>
            <h6 className="dashboardLink my-4">سطح دسترسی</h6>
          </div>
        </div>
      </div>
    </div>
  );
};

export default DashboardUsers;
