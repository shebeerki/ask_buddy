import { Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "./pages/AppLayout";
import AuthCallbackPage from "./pages/AuthCallbackPage";
import ChatPage from "./pages/ChatPage";
import DocumentsPage from "./pages/DocumentsPage";
import LandingPage from "./pages/LandingPage";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/auth/callback" element={<AuthCallbackPage />} />
      <Route element={<AppLayout />}>
        {/* One route for new and existing chats, so creating a chat doesn't remount the page. */}
        <Route path="/chat/:sessionId?" element={<ChatPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
