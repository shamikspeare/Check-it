// The start screen when a news article is open: one button checks it.

import Publisher from "../report/Publisher.jsx";

export default function Found({ article, onCheck, onManual }) {
  return (
    <div className="found">
      <div className="story">
        <Publisher name={article.outlet} url={article.page} />
        <p className="title">{article.title}</p>
      </div>
      <button className="main solid" onClick={onCheck}>Check this article</button>
      <button className="main clear" onClick={onManual}>Manual controls</button>
    </div>
  );
}
