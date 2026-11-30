import { Navigate, Route, Routes } from "react-router-dom";
import AppointmentDetailPage from "./pages/AppointmentDetail";
import AppointmentList from "./pages/AppointmentList";
import DoctorPicker from "./pages/DoctorPicker";

export default function App() {
  return (
    <div className="app">
      <Routes>
        <Route path="/" element={<DoctorPicker />} />
        <Route path="/doctor/:doctorId" element={<AppointmentList />} />
        <Route path="/appointment/:appointmentId" element={<AppointmentDetailPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
