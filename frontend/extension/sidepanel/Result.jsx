import Report from "../report/Report.jsx";

export default function Result({ result, onNew }) {
  return (
    <>
      <Report result={result} />
      <div className="bottom"><button className="main pink" onClick={onNew}>New check</button></div>
    </>
  );
}
