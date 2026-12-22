import { parseFlight, shortDate, STATUS_WORDS, toneOf, type FlightStatus, type Leg, type Notice } from "../lib/flight";
import { useBlockCtx, type BlockProps } from "./core";

function Chip({ status }: { status: FlightStatus | "" }) {
  return status ? <span className={`flightchip ${toneOf(status)}`}>{STATUS_WORDS[status]}</span> : null;
}

/** A time with its zone, and the old time struck through when the airline moved it. */
function Time({ time, tz, was, later, end }: { time: string; tz: string; was: string; later: number; end?: boolean }) {
  if (!time) return null;
  return (
    <span className={`flighttime ${end ? "end" : ""}`}>
      <span>
        {was && was !== time ? <s>{was}</s> : null}
        <b className={was && was !== time ? "moved" : ""}>{time}</b>
        {later ? <sup>{later > 0 ? `+${later}` : later}</sup> : null}
      </span>
      {tz ? <small>{tz}</small> : null}
    </span>
  );
}

const landing = (leg: Leg) => [leg.to.terminal && `Terminal ${leg.to.terminal}`, leg.to.gate && `Gate ${leg.to.gate}`].filter(Boolean).join(", ");

function LegView({ leg, chip }: { leg: Leg; chip: boolean }) {
  const head = [leg.flight, leg.airline, shortDate(leg.date)].filter(Boolean);
  const facts = [
    ["Terminal", leg.from.terminal],
    ["Gate", leg.from.gate],
    ["Seat", leg.seat],
  ].filter(([, v]) => v);
  return (
    <li className={`flightleg ${leg.status === "cancelled" ? "gone" : ""}`}>
      <div className="flighthead">
        {head.map((h) => (
          <span key={h}>{h}</span>
        ))}
        {chip ? <Chip status={leg.status} /> : null}
      </div>
      <div className="flightroute" role="img" aria-label={`${leg.from.city || leg.from.code} to ${leg.to.city || leg.to.code}`}>
        <span className="flightcode">{leg.from.code}</span>
        <span className="flightpath">
          <i>{leg.duration}</i>
        </span>
        <span className="flightcode">{leg.to.code}</span>
      </div>
      <div className="flightends">
        <span>
          {leg.from.city ? <span className="flightcity">{leg.from.city}</span> : null}
          <Time time={leg.depart} tz={leg.departTz} was={leg.wasDepart} later={0} />
        </span>
        <span className="end">
          {leg.to.city ? <span className="flightcity">{leg.to.city}</span> : null}
          <Time time={leg.arrive} tz={leg.arriveTz} was={leg.wasArrive} later={leg.later} end />
          {landing(leg) ? <span className="flightcity">{landing(leg)}</span> : null}
        </span>
      </div>
      {facts.length ? (
        <dl className="flightfacts">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </li>
  );
}

function NoticeView({ notice }: { notice: Notice }) {
  const { say } = useBlockCtx();
  const taps = notice.options.filter((o) => o.url || o.say);
  return (
    <div className={`flightnotice ${notice.tone}`}>
      {notice.title ? <b>{notice.title}</b> : null}
      {notice.text ? <p>{notice.text}</p> : null}
      {notice.deadline ? <span className="flightby">By {shortDate(notice.deadline)}</span> : null}
      {taps.length ? (
        <div className="buttons">
          {taps.map((o, i) =>
            o.url ? (
              <a key={i} className="button small" href={o.url} target="_blank" rel="noopener noreferrer">
                {o.label}
              </a>
            ) : (
              <button key={i} type="button" className="button small" onClick={() => say(o.say, true)}>
                {o.label}
              </button>
            ),
          )}
        </div>
      ) : null}
    </div>
  );
}

/** A booking as a boarding pass: each leg with its route, times and seat, then the booking and who flies, then what the airline says. */
export function FlightCard({ block }: BlockProps) {
  const flight = parseFlight(block);
  if (!flight.legs.length) return null;
  const top = flight.title || flight.airline || flight.legs[0].airline;
  return (
    <section className="flight">
      <div className="flightpass">
        {top || flight.status ? (
          <header>
            <h3>{top}</h3>
            <Chip status={flight.status} />
          </header>
        ) : null}
        <ol>
          {flight.legs.map((leg, i) => (
            <LegView key={i} leg={leg} chip={flight.legs.length > 1 && leg.status !== "" && leg.status !== flight.status} />
          ))}
        </ol>
        {flight.booking || flight.passengers.length ? (
          <footer>
            {flight.booking ? (
              <dl className="flightfacts">
                <div>
                  <dt>Booking</dt>
                  <dd>{flight.booking}</dd>
                </div>
              </dl>
            ) : null}
            <ul>
              {flight.passengers.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </footer>
        ) : null}
      </div>
      {flight.notices.map((n, i) => (
        <NoticeView key={i} notice={n} />
      ))}
    </section>
  );
}
