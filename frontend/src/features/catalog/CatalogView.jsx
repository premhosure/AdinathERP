import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../../lib/apiClient";

export default function CatalogView({ accessToken, currentUser }) {
  const canWriteCatalog =
    !currentUser.is_read_only &&
    currentUser.permissions?.includes("catalog:write");
  const canReadCatalog = currentUser.permissions?.includes("catalog:read");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");

  const [categories, setCategories] = useState([]);
  const [brands, setBrands] = useState([]);
  const [units, setUnits] = useState([]);
  const [products, setProducts] = useState([]);

  const [newCategory, setNewCategory] = useState({
    code: "",
    name: "",
    default_track_batches: false,
    default_track_expiry: false,
  });
  const [newBrand, setNewBrand] = useState({ code: "", name: "" });
  const [newUnit, setNewUnit] = useState({
    code: "",
    name: "",
    is_fractional_allowed: false,
  });
  const [newProduct, setNewProduct] = useState({
    sku: "",
    name: "",
    category_id: "",
    brand_id: "",
    base_unit_id: "",
    hsn_sac_code: "",
    track_batches: false,
    track_expiry: false,
  });

  const loadCatalog = useCallback(
    async (searchTerm = "") => {
      if (!canReadCatalog) {
        setLoading(false);
        return;
      }
      setLoading(true);
      setError("");
      try {
        const query = searchTerm.trim()
          ? `?search=${encodeURIComponent(searchTerm.trim())}`
          : "";
        const [catList, brandList, unitList, prodList] = await Promise.all([
          apiRequest("/api/v1/catalog/categories", { accessToken }),
          apiRequest("/api/v1/catalog/brands", { accessToken }),
          apiRequest("/api/v1/catalog/units", { accessToken }),
          apiRequest(`/api/v1/catalog/products${query}`, { accessToken }),
        ]);

        setCategories(catList || []);
        setBrands(brandList || []);
        setUnits(unitList || []);
        setProducts(prodList || []);

        setNewProduct((prev) => ({
          ...prev,
          category_id: prev.category_id || catList?.[0]?.id || "",
          base_unit_id: prev.base_unit_id || unitList?.[0]?.id || "",
        }));
      } catch (err) {
        setError(err.message || "Failed to load catalog.");
      } finally {
        setLoading(false);
      }
    },
    [accessToken, canReadCatalog]
  );

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  async function handleCreateCategory(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/catalog/categories", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: newCategory,
      });
      setNewCategory({
        code: "",
        name: "",
        default_track_batches: false,
        default_track_expiry: false,
      });
      setNotice("Category created.");
      await loadCatalog(search);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateBrand(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/catalog/brands", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: newBrand,
      });
      setNewBrand({ code: "", name: "" });
      setNotice("Brand created.");
      await loadCatalog(search);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateUnit(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/catalog/units", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: newUnit,
      });
      setNewUnit({ code: "", name: "", is_fractional_allowed: false });
      setNotice("Unit created.");
      await loadCatalog(search);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleCreateProduct(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await apiRequest("/api/v1/catalog/products", {
        method: "POST",
        accessToken,
        autoIdempotency: true,
        body: {
          ...newProduct,
          brand_id: newProduct.brand_id || null,
          hsn_sac_code: newProduct.hsn_sac_code || null,
        },
      });
      setNewProduct((prev) => ({
        ...prev,
        sku: "",
        name: "",
        hsn_sac_code: "",
      }));
      setNotice("Product created.");
      await loadCatalog(search);
    } catch (err) {
      setError(err.message);
    }
  }

  if (!canReadCatalog) {
    return (
      <section className="panel">
        <h2>Restricted Access</h2>
        <p className="subtitle">
          Your role does not include <code>catalog:read</code> permissions.
        </p>
      </section>
    );
  }

  return (
    <div>
      {error ? (
        <p className="error-banner" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="success-banner" role="status">
          {notice}
        </p>
      ) : null}

      {loading ? (
        <section className="panel">
          <p>Loading catalog, units, and products...</p>
        </section>
      ) : (
        <div className="panel-grid">
          <section className="panel">
            <h2>Categories &amp; Brands</h2>
            <ul className="item-list">
              {categories.map((cat) => (
                <li key={cat.id} className="item-row">
                  <div>
                    <strong>
                      {cat.code} — {cat.name}
                    </strong>
                    <div className="item-meta">
                      <span>
                        {cat.default_track_batches ? "Batches" : "Non-batch"}
                      </span>
                      {cat.default_track_expiry ? <span>Expiry</span> : null}
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {canWriteCatalog ? (
              <form
                onSubmit={handleCreateCategory}
                className="stack-form divider-top"
              >
                <h3>Add Category</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Category Code</span>
                    <input
                      type="text"
                      placeholder="SEEDS"
                      value={newCategory.code}
                      onChange={(e) =>
                        setNewCategory((prev) => ({
                          ...prev,
                          code: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Category Name</span>
                    <input
                      type="text"
                      placeholder="Seeds"
                      value={newCategory.name}
                      onChange={(e) =>
                        setNewCategory((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Add Category
                </button>
              </form>
            ) : null}

            <h3 className="divider-top">Brands ({brands.length})</h3>
            <ul className="item-list">
              {brands.map((brand) => (
                <li key={brand.id} className="item-row">
                  <strong>
                    {brand.code} — {brand.name}
                  </strong>
                </li>
              ))}
            </ul>

            {canWriteCatalog ? (
              <form
                onSubmit={handleCreateBrand}
                className="stack-form divider-top"
              >
                <div className="two-col">
                  <label className="field">
                    <span>Brand Code</span>
                    <input
                      type="text"
                      placeholder="BAYER"
                      value={newBrand.code}
                      onChange={(e) =>
                        setNewBrand((prev) => ({
                          ...prev,
                          code: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Brand Name</span>
                    <input
                      type="text"
                      placeholder="Bayer CropScience"
                      value={newBrand.name}
                      onChange={(e) =>
                        setNewBrand((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <button type="submit" className="btn-secondary">
                  Add Brand
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Measurement Units</h2>
            <ul className="item-list">
              {units.map((unit) => (
                <li key={unit.id} className="item-row">
                  <div>
                    <strong>
                      {unit.code} — {unit.name}
                    </strong>
                    <div className="item-meta">
                      <span>
                        {unit.is_fractional_allowed
                          ? "Fractional allowed"
                          : "Whole units only"}
                      </span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {canWriteCatalog ? (
              <form
                onSubmit={handleCreateUnit}
                className="stack-form divider-top"
              >
                <h3>Add Unit</h3>
                <div className="two-col">
                  <label className="field">
                    <span>Unit Code</span>
                    <input
                      type="text"
                      placeholder="KG"
                      value={newUnit.code}
                      onChange={(e) =>
                        setNewUnit((prev) => ({
                          ...prev,
                          code: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Unit Name</span>
                    <input
                      type="text"
                      placeholder="Kilogram"
                      value={newUnit.name}
                      onChange={(e) =>
                        setNewUnit((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={newUnit.is_fractional_allowed}
                    onChange={(e) =>
                      setNewUnit((prev) => ({
                        ...prev,
                        is_fractional_allowed: e.target.checked,
                      }))
                    }
                  />
                  <span>Allow fractional quantities</span>
                </label>
                <button type="submit" className="btn-primary">
                  Add Unit
                </button>
              </form>
            ) : null}
          </section>

          <section className="panel">
            <h2>Products ({products.length})</h2>
            <div className="search-row">
              <input
                type="search"
                aria-label="Search products"
                placeholder="Search SKU or name..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <button
                type="button"
                className="btn-secondary"
                onClick={() => loadCatalog(search)}
              >
                Search
              </button>
            </div>

            <ul className="item-list">
              {products.map((prod) => (
                <li key={prod.id} className="item-row">
                  <div>
                    <strong>
                      {prod.sku} — {prod.name}
                    </strong>
                    <div className="item-meta">
                      <span>
                        {prod.track_batches ? "Batch tracked" : "No batch"}
                      </span>
                      {prod.track_expiry ? (
                        <span>
                          Expiry ({prod.near_expiry_alert_days}d alert)
                        </span>
                      ) : null}
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            {canWriteCatalog && categories.length > 0 && units.length > 0 ? (
              <form
                onSubmit={handleCreateProduct}
                className="stack-form divider-top"
              >
                <h3>Add Product</h3>
                <div className="two-col">
                  <label className="field">
                    <span>SKU</span>
                    <input
                      type="text"
                      placeholder="UREA-50"
                      value={newProduct.sku}
                      onChange={(e) =>
                        setNewProduct((prev) => ({
                          ...prev,
                          sku: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                  <label className="field">
                    <span>Product Name</span>
                    <input
                      type="text"
                      placeholder="Neem Coated Urea"
                      value={newProduct.name}
                      onChange={(e) =>
                        setNewProduct((prev) => ({
                          ...prev,
                          name: e.target.value,
                        }))
                      }
                      required
                    />
                  </label>
                </div>
                <div className="two-col">
                  <label className="field">
                    <span>Category</span>
                    <select
                      value={newProduct.category_id}
                      onChange={(e) =>
                        setNewProduct((prev) => ({
                          ...prev,
                          category_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {categories.map((cat) => (
                        <option key={cat.id} value={cat.id}>
                          {cat.code} — {cat.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Base Unit</span>
                    <select
                      value={newProduct.base_unit_id}
                      onChange={(e) =>
                        setNewProduct((prev) => ({
                          ...prev,
                          base_unit_id: e.target.value,
                        }))
                      }
                      required
                    >
                      {units.map((unit) => (
                        <option key={unit.id} value={unit.id}>
                          {unit.code} — {unit.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <button type="submit" className="btn-primary">
                  Add Product
                </button>
              </form>
            ) : null}
          </section>
        </div>
      )}
    </div>
  );
}
