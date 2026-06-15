import { useState } from "react";
import { Layout } from "./components/Layout.jsx";
import Dashboard      from "./pages/Dashboard.jsx";
import Transactions   from "./pages/Transactions.jsx";
import Users          from "./pages/Users.jsx";
import Cards          from "./pages/Cards.jsx";
import Merchants      from "./pages/Merchants.jsx";
import Schema         from "./pages/Schema.jsx";
import FraudTrail     from "./pages/FraudTrail.jsx";
import Configurations from "./pages/Configurations.jsx";

const ROUTES = {
  dashboard:     { label: "Dashboard",      page: Dashboard },
  transactions:  { label: "Transactions",   page: Transactions },
  fraudTrail:    { label: "Fraud Trail",    page: FraudTrail },
  schema:        { label: "Schema",         page: Schema },
  users:         { label: "Users",          page: Users },
  cards:         { label: "Cards",          page: Cards },
  merchants:     { label: "Merchants",      page: Merchants },
  configurations:{ label: "Configurations", page: Configurations },
};

export default function App() {
  const initial = (location.hash || "").replace("#", "") || "dashboard";
  const [route, setRoute] = useState(ROUTES[initial] ? initial : "dashboard");

  const go = (key) => {
    setRoute(key);
    history.replaceState(null, "", "#" + key);
  };

  const Page = ROUTES[route].page;
  return (
    <Layout routes={ROUTES} active={route} onNavigate={go}>
      <Page />
    </Layout>
  );
}
