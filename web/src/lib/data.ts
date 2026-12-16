import { createContext, useContext } from "react";
import type { Catalog, Site } from "./api";

export const emptySite: Site = {
  name: "Koda Voice", contact_url: "", contact_label: "", demo_enabled: false, test_mode: false,
  max_text_length: 2000, demo_max_chars: 160, prices: { starter: "", creator: "", business: "" },
};
export const emptyCatalog: Catalog = { voices: [], styles: [], languages: [], themes: [] };
export const DataContext = createContext({ site: emptySite, catalog: emptyCatalog });
export const useData = () => useContext(DataContext);
