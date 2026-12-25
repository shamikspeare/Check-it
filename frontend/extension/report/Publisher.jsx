// A publisher's logo and name. The logos are saved in public/logos, so showing a result never tells another site what was checked.
// Without a logo it is a circle with the name's first letter.

import LOGOS from "./logos.json";

const hostOf = (url) => (URL.canParse(url) ? new URL(url).hostname : "");

const logoOf = (name, url) => {
  const host = hostOf(url);
  return LOGOS.find((l) => l.hosts.some((h) => host === h || host.endsWith(`.${h}`))) ?? LOGOS.find((l) => l.name === name);
};

export default function Publisher({ name, url }) {
  const logo = logoOf(name, url);
  const shown = name || logo?.name || hostOf(url).replace(/^www\./, "") || "Unknown publisher";
  return (
    <span className="publisher">
      {logo ? <img src={`logos/${logo.file}`} alt="" /> : <i aria-hidden="true">{shown.replace(/^the /i, "")[0].toUpperCase()}</i>}
      <b>{shown}</b>
    </span>
  );
}
