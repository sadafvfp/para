import React, { useState, useEffect } from "react";
import DatePicker from "react-multi-date-picker";
import TimePicker from "react-multi-date-picker/plugins/time_picker";
import persian from "react-date-object/calendars/persian";
import persian_fa from "react-date-object/locales/persian_fa";
import Button from "react-multi-date-picker/components/button";

const PersianDatePicker = (props) => {
  const [selectedTime, setSelectedTime] = useState(props.startDate);
  const todayDate = new Date();

  useEffect(() => {
    if (props.dateType === "end") {
      setSelectedTime(props.endDate);
    } else {
      setSelectedTime(props.startDate);
    }
  }, [props.dateType]);

  return (
    <DatePicker
      calendar={persian}
      locale={persian_fa}
      calendarPosition="bottom-left"
      hideOnScroll
      render={
        <Button
          className="text-light bg-dark rounded-1"
          placeholder="انتخاب شروع بازه"
        />
      }
      format="MM/DD/YYYY HH:mm:ss"
      plugins={[<TimePicker position="bottom" />]}
    />
  );
};

export default PersianDatePicker;
