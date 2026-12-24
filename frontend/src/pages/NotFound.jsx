import { Link } from "react-router-dom";

import { ROUTE_PATHS } from "@/constants/RoutePaths";

/** Shown for any address that matches no page. */
const NotFound = () => {
  return (
    <div className="flex flex-col gap-3 p-6">
      <h1 className="m-0 text-3xl font-bold">404 Not Found</h1>
      <p className="m-0">This page does not exist.</p>
      <Link
        to={ROUTE_PATHS.PERSONAL_DASHBOARD}
        className="text-sm font-medium text-primary underline-offset-4 hover:underline"
      >
        Go to your dashboard
      </Link>
    </div>
  );
};

export default NotFound;
