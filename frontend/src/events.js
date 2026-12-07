import { EVENTS_URL } from './api';

const RECONNECT_MS = 2000;

/** Keep a WebSocket to /ws/events open, reconnecting when it drops. Returns a function that stops it. */
export function connectEvents({ onOpen, onMessage, onClose }) {
  let socket;
  let timer;
  let stopped = false;

  const open = () => {
    socket = new WebSocket(EVENTS_URL);
    socket.onopen = () => !stopped && onOpen();
    socket.onmessage = (event) => !stopped && onMessage(JSON.parse(event.data));
    socket.onclose = () => {
      if (stopped) return;
      onClose();
      timer = setTimeout(open, RECONNECT_MS);
    };
  };

  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    socket.close();
  };
}
