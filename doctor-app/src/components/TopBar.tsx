import { Link } from "react-router-dom";
import { useAuth } from "../auth";
import Clock from "./Clock";
import ProfileMenu from "./ProfileMenu";

export default function TopBar() {
  const { doctor, ready, openLogin, clinic } = useAuth();
  return (
    <header className="topbar">
      <div className="topbar-side" />
      <Link to="/" className="hospital">
        {clinic?.hospital_name ?? " "}
      </Link>
      <div className="topbar-side topbar-right">
        {clinic && <Clock timeZone={clinic.timezone} />}
        {doctor ? (
          <ProfileMenu />
        ) : (
          <button className="primary login-btn" onClick={openLogin} disabled={!ready}>
            Provider Login
          </button>
        )}
      </div>
    </header>
  );
}
