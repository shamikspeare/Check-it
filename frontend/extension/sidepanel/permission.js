import { useEffect, useState } from "react";

// Whether the user allowed an optional permission (undefined until Chrome has answered), and the function that asks for it.
// Chrome only lets us ask right after a click. It answers true without asking if the user allowed it before.
export function usePermission(wanted) {
  const [allowed, setAllowed] = useState();
  useEffect(() => {
    const read = () => chrome.permissions.contains(wanted).then(setAllowed);
    read();
    chrome.permissions.onAdded.addListener(read);
    chrome.permissions.onRemoved.addListener(read);
    return () => {
      chrome.permissions.onAdded.removeListener(read);
      chrome.permissions.onRemoved.removeListener(read);
    };
  }, []);
  return [allowed, () => chrome.permissions.request(wanted)];
}
