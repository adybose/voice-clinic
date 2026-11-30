import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth";
import LoginModal from "./components/LoginModal";
import TopBar from "./components/TopBar";
import AppointmentDetailPage from "./pages/AppointmentDetail";
import DoctorPage from "./pages/DoctorPage";
import InboxPage from "./pages/Inbox";
import Landing from "./pages/Landing";

export default function App() {
  return (
    <AuthProvider>
      <TopBar />
      <div className="app">
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/doctor/:doctorId" element={<DoctorPage />} />
          <Route path="/appointment/:appointmentId" element={<AppointmentDetailPage />} />
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
      <LoginModal />
    </AuthProvider>
  );
}
