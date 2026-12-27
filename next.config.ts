import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Standalone-сборка: в Docker-образ попадает только сервер и нужные зависимости.
  output: "standalone",
};

export default nextConfig;
