import React from "react";
import { Marker, Popup } from "react-leaflet";
import GoToStationButton from "./GoToStationButton";

const MyCustomMarker = (props) => {
  const convertToJalali = (x) => {
    const A = x.slice(0, 10);
    const B = x.slice(11, 19);
    const C = new Date(A);
    const D = new Intl.DateTimeFormat("fa-IR").format(C);
    return D + " " + "(" + B + ")";
  };

  const shouldShowTheWord = () => {
    const shouldShow = /^ایستگاه/;
    return !shouldShow.test(props.information.stationName);
  };

  if (
    !props.information ||
    !props.information.latitude ||
    !props.information.longitude
  ) {
    return null; // or handle the case in another way
  }

  console.log(props);

  return (
    <div>
      <Marker
        position={[props.information.latitude, props.information.longitude]}
      >
        <Popup
          position={[props.information.latitude, props.information.longitude]}
        >
          <div className="text-center pr-2 pt-2">
            <div width="100%">
              <h6 className="mx-2 d-inline">داده های محیطی</h6>
            </div>
            <div className="border p-4">
              {shouldShowTheWord() ? (
                <h6 className="mt-3">
                  ایستگاه {props.information.stationName}
                </h6>
              ) : (
                <h6 className="mt-3">{props.information.stationName}</h6>
              )}
              <h6>
                {props.information.city} - {props.information.province}
              </h6>
              <hr />
              <h6 dir="rtl">شاخص کیفیت هوا (AQI): {props.information.AQI}</h6>
              <h6 dir="rtl">
                آلاینده عامل: <span>{props.information.mainPollutant}</span>
              </h6>
              <hr />
              <h6 dir="rtl">
                آخرین دیتا:
                <span dir="ltr" className="ss01">
                  {convertToJalali(props.information.ccreated_datetime)}
                </span>
              </h6>
              <br />
              <GoToStationButton theRouteUrl={props.information.slug} />
            </div>
          </div>
        </Popup>
      </Marker>
    </div>
  );
};
export default MyCustomMarker;
