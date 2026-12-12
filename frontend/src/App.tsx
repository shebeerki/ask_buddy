import { Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "./pages/AppLayout";
import AuthCallbackPage from "./pages/AuthCallbackPage";
import ChatPage from "./pages/ChatPage";
import ClassesPage from "./pages/ClassesPage";
import DocumentsPage from "./pages/DocumentsPage";
import LandingPage from "./pages/LandingPage";
import PeoplePage from "./pages/admin/PeoplePage";
import ResourcesPage from "./pages/admin/ResourcesPage";
import SchoolsPage from "./pages/admin/SchoolsPage";
import { AdminLayout } from "./pages/admin/shared";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/auth/callback" element={<AuthCallbackPage />} />
      <Route element={<AppLayout />}>
        {/* One route for new and existing chats, so creating a chat doesn't remount the page. */}
        <Route path="/chat/:sessionId?" element={<ChatPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/classes" element={<ClassesPage />} />
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<Navigate to="resources" replace />} />
          <Route path="resources" element={<ResourcesPage />} />
          <Route path="people" element={<PeoplePage />} />
          <Route path="schools" element={<SchoolsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
