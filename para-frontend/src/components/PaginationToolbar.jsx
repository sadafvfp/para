import React, { useState } from "react";
import Button from "react-bootstrap/Button";
import ButtonGroup from "react-bootstrap/ButtonGroup";
import ButtonToolbar from "react-bootstrap/ButtonToolbar";

const PaginationToolbar = (props) => {
  const isPreviousDisabled = props.pageNumber === 1;
  const isNextDisabled = props.pageNumber === props.totalPageNumber;

  const onHandleClick = (x) => {
    setPageNumber(pageNumber + x);
  };

  const handleButtonClick = (change) => {
    const newPage = props.pageNumber + change;
    if (newPage >= 1 && newPage <= props.totalPageNumber) {
      onHandleClick(change);
    }
  };

  return (
    <ButtonToolbar aria-label="Toolbar with button groups mx-auto">
      <ButtonGroup className="me-2" aria-label="First group">
        <Button
          variant="secondary"
          className={`border-1 ${isPreviousDisabled ? "disabled" : ""}`}
          onClick={() => onHandleClick(-1)}
        >
          &#8249;
        </Button>
        <Button
          onClick={() => handleButtonClick(0)}
          className="active border-1"
          variant="secondary"
        >
          {props.pageNumber}
        </Button>
        <Button
          className={`border-1 ${isNextDisabled ? "disabled" : ""}`}
          variant="secondary"
          onClick={() => handleButtonClick(1)}
        >
          {props.pageNumber + 1}
        </Button>
        <Button
          variant="secondary"
          className={`border-1 ${isNextDisabled ? "disabled" : ""}`}
          onClick={() => handleButtonClick(1)}
        >
          &#8250;
        </Button>
      </ButtonGroup>
    </ButtonToolbar>
  );
};
export default PaginationToolbar;
