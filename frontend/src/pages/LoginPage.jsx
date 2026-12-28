import React, { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import { Shield, Lock, User, Mail, AlertTriangle, ArrowRight } from "lucide-react";

export function LoginPage() {
  const { login, register, hasUsers, backendReachable, isAuthenticated } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState(hasUsers ? "login" : "register");
  const [name, setName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (isAuthenticated) {
      navigate("/dashboard", { replace: true });
    }
  }, [isAuthenticated, navigate]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(username.trim() || email.trim(), password);
      } else {
        await register({
          name: name.trim(),
          username: username.trim(),
          email: email.trim(),
          password,
        });
      }
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err.message || "Authentication failed. Please verify your credentials.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#050811] text-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-[#080e1d] border border-slate-800/90 rounded-2xl p-8 shadow-2xl space-y-6">
        <div className="text-center space-y-2">
          <div className="w-12 h-12 mx-auto rounded-xl bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center">
            <Shield className="w-6 h-6 text-cyan-400" />
          </div>
          <h1 className="text-xl font-bold font-mono tracking-[0.18em] text-white">
            TRINETRA AI
          </h1>
          <p className="text-xs text-slate-400">
            Authorized Surveillance Command Center
          </p>
        </div>

        {!backendReachable && (
          <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              Backend server is currently unreachable. Start the Django Daphne server and refresh.
            </span>
          </div>
        )}

        {!hasUsers && (
          <div className="p-3 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-xs text-cyan-200">
            First-time setup: create the initial <strong>Administrator</strong> account to secure TRINETRA.
          </div>
        )}

        <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-[#050914] border border-slate-800">
          <button
            type="button"
            onClick={() => { setMode("login"); setError(null); }}
            className={`py-2 rounded-lg text-xs font-semibold transition-colors ${
              mode === "login"
                ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                : "text-slate-400 hover:text-white"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => { setMode("register"); setError(null); }}
            className={`py-2 rounded-lg text-xs font-semibold transition-colors ${
              mode === "register"
                ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                : "text-slate-400 hover:text-white"
            }`}
          >
            {hasUsers ? "Create Operator" : "Admin Setup"}
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          {mode === "register" && (
            <div>
              <label className="block text-slate-300 font-medium mb-1">Full Name</label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Security Operator Name"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-[#050914] border border-slate-800 text-white focus:outline-none focus:border-cyan-400"
                  required
                />
              </div>
            </div>
          )}

          <div>
            <label className="block text-slate-300 font-medium mb-1">
              {mode === "login" ? "Username or Email" : "Username"}
            </label>
            <div className="relative">
              <User className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={mode === "login" ? "admin or operator@domain.com" : "operator_01"}
                className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-[#050914] border border-slate-800 text-white focus:outline-none focus:border-cyan-400"
                required
              />
            </div>
          </div>

          {mode === "register" && (
            <div>
              <label className="block text-slate-300 font-medium mb-1">Email Address</label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator@organization.com"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-[#050914] border border-slate-800 text-white focus:outline-none focus:border-cyan-400"
                  required
                />
              </div>
            </div>
          )}

          <div>
            <label className="block text-slate-300 font-medium mb-1">Password</label>
            <div className="relative">
              <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "Minimum 8 characters" : "Enter password"}
                minLength={mode === "register" ? 8 : 1}
                className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-[#050914] border border-slate-800 text-white focus:outline-none focus:border-cyan-400"
                required
              />
            </div>
          </div>

          {error && (
            <div className="p-2.5 rounded-xl bg-red-500/15 border border-red-500/40 text-red-300 text-[11px]">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 text-slate-950 font-bold text-xs flex items-center justify-center gap-2 hover:opacity-95 disabled:opacity-60 transition-opacity"
          >
            <span>
              {submitting
                ? "Authenticating..."
                : mode === "login"
                ? "Sign In to Command Center"
                : hasUsers
                ? "Create Operator Account"
                : "Create Administrator & Enter"}
            </span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>
      </div>
    </div>
  );
}

export default LoginPage;
