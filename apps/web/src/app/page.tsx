import { ApiStatus } from "@/components/status/ApiStatus";
import styles from "./page.module.css";

export default function Home() {
  return (
    <main className={styles.main}>
      <span className={styles.badge}>Stage A — local prototype</span>
      <h1 className={styles.title}>AI Sales Workforce</h1>
      <p className={styles.lead}>
        Configurable AI sales workforce with human governance. Foundation build (Sprint P0).
      </p>
      <ApiStatus />
    </main>
  );
}
