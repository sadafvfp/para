// DateInput component

import React, { useState, useEffect } from "react";
import { Datepicker } from "@ijavad805/react-datepicker";

const DateInput = (props) => {
  const [selectedTime, setSelectedTime] = useState(props.startDate);

  useEffect(() => {
    if (props.dateType === "end") {
      setSelectedTime(props.endDate);
    } else {
      setSelectedTime(props.startDate);
    }
  }, [props.dateType]);

  const isBeforeStartDate = (day, startDate) => {
    const dayDate = new Date(day);
    const startDateDate = new Date(startDate);
    return dayDate < startDateDate;
  };

  const isAfterToday = (day) => {
    const dayDate = new Date(day);
    return dayDate > props.endDate;
  };

  useEffect(() => {
    // Update the parent component's state when selectedTime changes
    props.onChange(selectedTime);
  }, [selectedTime, props]);

  return (
    <Datepicker
      value={selectedTime}
      onChange={(newDate) => setSelectedTime(newDate)}
      disabledDate={(day) =>
        isBeforeStartDate(day, props.startDate) || isAfterToday(day)
      }
    />
  );
};

export default DateInput;
