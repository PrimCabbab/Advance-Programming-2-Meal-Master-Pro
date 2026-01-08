import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import requests
from PIL import Image, ImageTk
from io import BytesIO
import json
import webbrowser
from datetime import datetime, timedelta
import threading
from queue import Queue
import time

# ================= API =================

class MealAPI:
    BASE = "https://www.themealdb.com/api/json/v1/1/"

    def __init__(self):
        self.cache = {}
        self.session = requests.Session()
        
    def get(self, endpoint):
        """Cached API requests with error handling"""
        if endpoint in self.cache:
            return self.cache[endpoint]
            
        try:
            response = self.session.get(self.BASE + endpoint, timeout=10)
            response.raise_for_status()
            data = response.json()
            self.cache[endpoint] = data
            return data
        except requests.exceptions.RequestException as e:
            raise APIError(f"API request failed: {str(e)}")
        except json.JSONDecodeError:
            raise APIError("Invalid API response")

    def search(self, name):
        return self.get(f"search.php?s={name}")

    def ingredient(self, ing):
        return self.get(f"filter.php?i={ing}")

    def category(self, cat):
        return self.get(f"filter.php?c={cat}")

    def area(self, area):
        return self.get(f"filter.php?a={area}")

    def details(self, meal_id):
        return self.get(f"lookup.php?i={meal_id}")

    def random(self):
        return self.get("random.php")

    def categories(self):
        return self.get("list.php?c=list")

    def areas(self):
        return self.get("list.php?a=list")

    def ingredients(self):
        return self.get("list.php?i=list")

    def filter_by_multiple(self, **kwargs):
        """Advanced filtering with multiple criteria"""
        endpoint = "filter.php?"
        params = []
        if kwargs.get('category'):
            params.append(f"c={kwargs['category']}")
        if kwargs.get('area'):
            params.append(f"a={kwargs['area']}")
        if kwargs.get('ingredient'):
            params.append(f"i={kwargs['ingredient']}")
        return self.get(endpoint + "&".join(params))

    def search_by_first_letter(self, letter):
        return self.get(f"search.php?f={letter}")

    def list_all_ingredients(self):
        return self.get("list.php?i=list")


# ================= EXCEPTIONS =================

class APIError(Exception):
    pass

class ValidationError(Exception):
    pass


# ================= MODEL =================

class Meal:
    def __init__(self, data):
        self.id = data["idMeal"]
        self.name = data["strMeal"]
        self.category = data["strCategory"]
        self.area = data["strArea"]
        self.instructions = data["strInstructions"]
        self.image = data["strMealThumb"]
        self.youtube = data.get("strYoutube", "")
        self.source = data.get("strSource", "")
        self.tags = data.get("strTags", "").split(",") if data.get("strTags") else []
        
        # Enhanced ingredients with quantities
        self.ingredients = []
        for i in range(1, 21):
            ingredient = data.get(f"strIngredient{i}")
            measure = data.get(f"strMeasure{i}")
            if ingredient and ingredient.strip():
                self.ingredients.append({
                    "name": ingredient.strip(),
                    "measure": measure.strip() if measure else ""
                })
        
        # Calculate estimated prep time (simulated)
        self.prep_time = self._estimate_prep_time()
        
    def _estimate_prep_time(self):
        """Estimate preparation time based on ingredients and instructions"""
        base_time = 20
        ingredient_time = len(self.ingredients) * 2
        instruction_time = len(self.instructions.split()) // 10
        return base_time + ingredient_time + instruction_time
    
    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "area": self.area,
            "prep_time": self.prep_time,
            "ingredients": self.ingredients
        }


class MealPlan:
    def __init__(self):
        self.meals = []
        self.schedule = {}  # date -> list of meals
        
    def add_meal(self, meal, date=None):
        if not date:
            date = datetime.now().date()
        
        if date not in self.schedule:
            self.schedule[date] = []
        
        self.schedule[date].append(meal)
        self.meals.append(meal)
        
    def remove_meal(self, meal_id, date=None):
        if date:
            if date in self.schedule:
                self.schedule[date] = [m for m in self.schedule[date] if m.id != meal_id]
        else:
            self.meals = [m for m in self.meals if m.id != meal_id]
            for date_key in self.schedule:
                self.schedule[date_key] = [m for m in self.schedule[date_key] if m.id != meal_id]
                
    def generate_shopping_list(self):
        """Generate consolidated shopping list from all meals"""
        shopping_list = {}
        for meal in self.meals:
            for ingredient in meal.ingredients:
                key = ingredient["name"].lower()
                if key in shopping_list:
                    if ingredient["measure"]:
                        shopping_list[key]["measure"] += f", {ingredient['measure']}"
                else:
                    shopping_list[key] = {
                        "name": ingredient["name"],
                        "measure": ingredient["measure"] or "to taste"
                    }
        return shopping_list
    
    def get_nutrition_summary(self):
        """Calculate estimated nutrition (simulated)"""
        total_meals = len(self.meals)
        return {
            "total_meals": total_meals,
            "total_ingredients": sum(len(m.ingredients) for m in self.meals),
            "avg_prep_time": sum(m.prep_time for m in self.meals) // max(1, total_meals)
        }


# ================= OBSERVER PATTERN =================

class Observable:
    def __init__(self):
        self._observers = []
        
    def attach(self, observer):
        self._observers.append(observer)
        
    def detach(self, observer):
        self._observers.remove(observer)
        
    def notify(self, event, data=None):
        for observer in self._observers:
            observer.update(event, data)


class Observer:
    def update(self, event, data):
        pass


# ================= STRATEGY PATTERN =================

class SearchStrategy:
    def search(self, api, query):
        pass


class NameSearchStrategy(SearchStrategy):
    def search(self, api, query):
        return api.search(query)


class IngredientSearchStrategy(SearchStrategy):
    def search(self, api, query):
        return api.ingredient(query)


class AdvancedSearchStrategy(SearchStrategy):
    def search(self, api, query):
        """Search by multiple criteria from query dict"""
        return api.filter_by_multiple(**query)


# ================= APP =================

class MealMaster(Observable):
    BG = "#f7f7f5"
    PANEL = "#ffffff"
    TEXT = "#1f1f1f"
    MUTED = "#6f6f6f"
    ACCENT = "#4caf50"
    DARK_BG = "#1a1a1a"
    DARK_PANEL = "#2d2d2d"
    DARK_TEXT = "#ffffff"

    def __init__(self, root):
        super().__init__()
        self.root = root
        self.root.title("MealMaster Pro")
        self.root.geometry("1300x800")
        self.root.configure(bg=self.BG)
        
        # Enable dark mode
        self.dark_mode = False
        self.setup_styles()
        
        # Initialize components
        self.api = MealAPI()
        self.image_cache = {}
        self.favorites = []
        self.meal_plan = MealPlan()
        self.search_strategy = NameSearchStrategy()
        
        # Threading
        self.image_queue = Queue()
        self.threads = []
        
        # State
        self.current_meal = None
        self.meals = []
        
        self.build_ui()
        self.load_filters()
        self.load_favorites()
        
        # Start image loader thread
        self.start_image_loader()

    # ---------- SETUP ----------

    def setup_styles(self):
        """Configure ttk styles"""
        style = ttk.Style()
        style.theme_use('clam')
        
        # Configure Treeview
        style.configure("Treeview",
            background=self.PANEL,
            foreground=self.TEXT,
            fieldbackground=self.PANEL,
            borderwidth=0
        )
        style.map('Treeview', background=[('selected', self.ACCENT)])

    def toggle_dark_mode(self):
        """Toggle between light and dark themes"""
        self.dark_mode = not self.dark_mode
        self.apply_theme()

    def apply_theme(self):
        """Apply current theme to all widgets"""
        bg = self.DARK_BG if self.dark_mode else self.BG
        panel = self.DARK_PANEL if self.dark_mode else self.PANEL
        text = self.DARK_TEXT if self.dark_mode else self.TEXT
        
        self.root.configure(bg=bg)
        # This would update all widgets - simplified for brevity

    # ---------- UI BUILDER ----------

    def build_ui(self):
        # Notebook for tabs
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Create tabs
        self.build_discover_tab()
        self.build_meal_plan_tab()
        self.build_shopping_tab()
        self.build_favorites_tab()
        self.build_settings_tab()
        
        # Status bar
        self.status_bar = tk.Label(self.root, text="Ready", bd=1, relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def build_discover_tab(self):
        """Build the main discovery tab"""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Discover")
        
        # Header
        header = tk.Frame(frame, bg=self.BG)
        header.pack(fill="x", padx=20, pady=(20, 10))
        
        tk.Label(
            header,
            text="Discover Meals",
            font=("Segoe UI", 24, "bold"),
            bg=self.BG,
            fg=self.TEXT
        ).pack(side="left")
        
        # Search with advanced options
        search_frame = tk.Frame(frame, bg=self.BG)
        search_frame.pack(fill="x", padx=20, pady=10)
        
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_frame, textvariable=self.search_var, font=("Segoe UI", 12), width=40)
        self.search_entry.pack(side="left", padx=(0, 10))
        self.search_entry.bind("<Return>", lambda e: self.search_name())
        
        ttk.Button(search_frame, text="Search", command=self.search_name).pack(side="left", padx=5)
        ttk.Button(search_frame, text="Advanced", command=self.show_advanced_search).pack(side="left", padx=5)
        ttk.Button(search_frame, text="Random", command=self.random).pack(side="left", padx=5)
        
        # Quick filters
        filter_frame = tk.Frame(frame, bg=self.BG)
        filter_frame.pack(fill="x", padx=20, pady=10)
        
        # Letter filter
        letters_frame = tk.Frame(filter_frame, bg=self.BG)
        letters_frame.pack(fill="x", pady=5)
        tk.Label(letters_frame, text="Browse by letter:", bg=self.BG, fg=self.MUTED).pack(side="left")
        
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            btn = tk.Button(letters_frame, text=letter, width=2,
                          command=lambda l=letter: self.search_by_letter(l),
                          font=("Segoe UI", 10), bg=self.PANEL, fg=self.TEXT)
            btn.pack(side="left", padx=1)
        
        # Category and area filters
        filters_subframe = tk.Frame(filter_frame, bg=self.BG)
        filters_subframe.pack(fill="x", pady=10)
        
        tk.Label(filters_subframe, text="Category:", bg=self.BG).pack(side="left")
        self.cat_var = tk.StringVar()
        self.cat_combo = ttk.Combobox(filters_subframe, textvariable=self.cat_var, state="readonly", width=20)
        self.cat_combo.pack(side="left", padx=(5, 20))
        
        tk.Label(filters_subframe, text="Area:", bg=self.BG).pack(side="left")
        self.area_var = tk.StringVar()
        self.area_combo = ttk.Combobox(filters_subframe, textvariable=self.area_var, state="readonly", width=20)
        self.area_combo.pack(side="left", padx=5)
        
        ttk.Button(filters_subframe, text="Apply Filters", command=self.apply_filters).pack(side="left", padx=20)
        
        # Main content
        content = tk.Frame(frame, bg=self.BG)
        content.pack(fill="both", expand=True, padx=20, pady=10)
        
        # Results list (Treeview for better display)
        columns = ("#", "Name", "Category", "Area", "Prep Time")
        self.results_tree = ttk.Treeview(content, columns=columns, show="headings", height=15)
        
        for col in columns:
            self.results_tree.heading(col, text=col)
            self.results_tree.column(col, width=100)
        
        self.results_tree.column("#", width=50)
        self.results_tree.column("Name", width=200)
        self.results_tree.column("Prep Time", width=100)
        
        self.results_tree.pack(side="left", fill="y", padx=(0, 20))
        self.results_tree.bind("<<TreeviewSelect>>", self.on_meal_select)
        
        # Scrollbar for tree
        scrollbar = ttk.Scrollbar(content, orient="vertical", command=self.results_tree.yview)
        scrollbar.pack(side="left", fill="y")
        self.results_tree.configure(yscrollcommand=scrollbar.set)
        
        # Details panel
        details_frame = tk.Frame(content, bg=self.PANEL, relief=tk.RAISED, bd=1)
        details_frame.pack(side="right", fill="both", expand=True)
        
        # Image and basic info
        top_frame = tk.Frame(details_frame, bg=self.PANEL)
        top_frame.pack(fill="x", padx=20, pady=20)
        
        self.image_label = tk.Label(top_frame, bg=self.PANEL)
        self.image_label.pack(side="left", padx=(0, 20))
        
        info_frame = tk.Frame(top_frame, bg=self.PANEL)
        info_frame.pack(side="left", fill="y")
        
        self.title_label = tk.Label(info_frame, font=("Segoe UI", 18, "bold"), bg=self.PANEL, fg=self.TEXT)
        self.title_label.pack(anchor="w")
        
        self.meta_label = tk.Label(info_frame, font=("Segoe UI", 12), bg=self.PANEL, fg=self.MUTED)
        self.meta_label.pack(anchor="w", pady=(5, 0))
        
        # Action buttons
        btn_frame = tk.Frame(info_frame, bg=self.PANEL)
        btn_frame.pack(anchor="w", pady=10)
        
        ttk.Button(btn_frame, text="Add to Plan", command=self.add_to_plan).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="Favorite", command=self.toggle_favorite).pack(side="left", padx=2)
        ttk.Button(btn_frame, text="View Video", command=self.open_youtube).pack(side="left", padx=2)
        
        # Tabbed details
        detail_notebook = ttk.Notebook(details_frame)
        detail_notebook.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        
        # Ingredients tab
        ingredients_frame = ttk.Frame(detail_notebook)
        detail_notebook.add(ingredients_frame, text="Ingredients")
        
        self.ingredients_text = tk.Text(ingredients_frame, wrap="word", font=("Segoe UI", 11),
                                        bg=self.PANEL, fg=self.TEXT, bd=0, height=8)
        self.ingredients_text.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Instructions tab
        instructions_frame = ttk.Frame(detail_notebook)
        detail_notebook.add(instructions_frame, text="Instructions")
        
        self.instructions_text = tk.Text(instructions_frame, wrap="word", font=("Segoe UI", 11),
                                         bg=self.PANEL, fg=self.TEXT, bd=0, height=8)
        self.instructions_text.pack(fill="both", expand=True, padx=10, pady=10)
        
        scrollbar_inst = ttk.Scrollbar(instructions_frame, orient="vertical", command=self.instructions_text.yview)
        scrollbar_inst.pack(side="right", fill="y")
        self.instructions_text.configure(yscrollcommand=scrollbar_inst.set)

    def build_meal_plan_tab(self):
        """Build meal planning tab with calendar"""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Meal Plan")
        
        # Calendar and planning interface
        planning_frame = tk.Frame(frame, bg=self.BG)
        planning_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Calendar view (simplified)
        calendar_frame = tk.LabelFrame(planning_frame, text="This Week", bg=self.BG, fg=self.TEXT)
        calendar_frame.pack(side="left", fill="both", expand=True, padx=(0, 20))
        
        days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        self.day_frames = {}
        
        for i, day in enumerate(days):
            day_frame = tk.Frame(calendar_frame, bg=self.PANEL, relief=tk.RAISED, bd=1)
            day_frame.grid(row=i//4, column=i%4, padx=5, pady=5, sticky="nsew")
            
            tk.Label(day_frame, text=day, bg=self.PANEL, fg=self.TEXT, font=("Segoe UI", 10, "bold")).pack(pady=5)
            
            listbox = tk.Listbox(day_frame, height=6, width=20, bd=0, bg=self.PANEL, fg=self.TEXT)
            listbox.pack(fill="both", expand=True, padx=5, pady=5)
            
            self.day_frames[day] = listbox
            
            # Make grid expandable
            calendar_frame.grid_columnconfigure(i%4, weight=1)
            calendar_frame.grid_rowconfigure(i//4, weight=1)
        
        # Plan summary
        summary_frame = tk.LabelFrame(planning_frame, text="Plan Summary", bg=self.BG, fg=self.TEXT)
        summary_frame.pack(side="right", fill="both", expand=True)
        
        self.summary_text = tk.Text(summary_frame, height=15, width=30, bg=self.PANEL, fg=self.TEXT, bd=0)
        self.summary_text.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Control buttons
        control_frame = tk.Frame(planning_frame, bg=self.BG)
        control_frame.pack(side="bottom", fill="x", pady=(20, 0))
        
        ttk.Button(control_frame, text="Clear Plan", command=self.clear_plan).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Export Plan", command=self.export_plan).pack(side="left", padx=5)
        ttk.Button(control_frame, text="Generate Shopping List", 
                  command=lambda: self.notebook.select(self.notebook.index("Shopping List"))).pack(side="left", padx=5)

    def build_shopping_tab(self):
        """Build shopping list tab"""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Shopping List")
        
        main_frame = tk.Frame(frame, bg=self.BG)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Shopping list
        list_frame = tk.LabelFrame(main_frame, text="Shopping List", bg=self.BG, fg=self.TEXT)
        list_frame.pack(side="left", fill="both", expand=True, padx=(0, 20))
        
        columns = ("Ingredient", "Quantity")
        self.shopping_tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=20)
        
        for col in columns:
            self.shopping_tree.heading(col, text=col)
            self.shopping_tree.column(col, width=150)
        
        self.shopping_tree.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Export options
        export_frame = tk.LabelFrame(main_frame, text="Export Options", bg=self.BG, fg=self.TEXT, width=200)
        export_frame.pack(side="right", fill="y")
        export_frame.pack_propagate(False)
        
        ttk.Button(export_frame, text="Export as Text", 
                  command=lambda: self.export_shopping_list("txt")).pack(pady=10, padx=20, fill="x")
        ttk.Button(export_frame, text="Export as JSON", 
                  command=lambda: self.export_shopping_list("json")).pack(pady=10, padx=20, fill="x")
        ttk.Button(export_frame, text="Export as PDF", 
                  command=lambda: self.export_shopping_list("pdf")).pack(pady=10, padx=20, fill="x")
        ttk.Button(export_frame, text="Print", 
                  command=self.print_shopping_list).pack(pady=10, padx=20, fill="x")

    def build_favorites_tab(self):
        """Build favorites tab"""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Favorites")
        
        main_frame = tk.Frame(frame, bg=self.BG)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Favorites list
        columns = ("Name", "Category", "Area", "Prep Time")
        self.favorites_tree = ttk.Treeview(main_frame, columns=columns, show="headings", height=20)
        
        for col in columns:
            self.favorites_tree.heading(col, text=col)
            self.favorites_tree.column(col, width=120)
        
        self.favorites_tree.pack(side="left", fill="both", expand=True, padx=(0, 20))
        self.favorites_tree.bind("<<TreeviewSelect>>", self.on_favorite_select)
        
        # Control buttons
        btn_frame = tk.Frame(main_frame, bg=self.BG)
        btn_frame.pack(side="right", fill="y", padx=20)
        
        ttk.Button(btn_frame, text="Remove Selected", 
                  command=self.remove_favorite).pack(pady=10, fill="x")
        ttk.Button(btn_frame, text="Add to Plan", 
                  command=self.add_favorite_to_plan).pack(pady=10, fill="x")
        ttk.Button(btn_frame, text="Export Favorites", 
                  command=self.export_favorites).pack(pady=10, fill="x")

    def build_settings_tab(self):
        """Build settings tab"""
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Settings")
        
        main_frame = tk.Frame(frame, bg=self.BG)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Settings options
        settings_frame = tk.LabelFrame(main_frame, text="Preferences", bg=self.BG, fg=self.TEXT)
        settings_frame.pack(fill="x", pady=10)
        
        # Dark mode toggle
        dark_mode_var = tk.BooleanVar(value=self.dark_mode)
        dark_mode_check = ttk.Checkbutton(settings_frame, text="Dark Mode", 
                                         variable=dark_mode_var,
                                         command=self.toggle_dark_mode)
        dark_mode_check.pack(anchor="w", padx=20, pady=10)
        
        # Cache settings
        cache_frame = tk.LabelFrame(main_frame, text="Cache Management", bg=self.BG, fg=self.TEXT)
        cache_frame.pack(fill="x", pady=10)
        
        ttk.Button(cache_frame, text="Clear Image Cache", 
                  command=self.clear_image_cache).pack(pady=10, padx=20, anchor="w")
        
        # Data management
        data_frame = tk.LabelFrame(main_frame, text="Data Management", bg=self.BG, fg=self.TEXT)
        data_frame.pack(fill="x", pady=10)
        
        ttk.Button(data_frame, text="Export All Data", 
                  command=self.export_all_data).pack(pady=10, padx=20, anchor="w")
        ttk.Button(data_frame, text="Import Data", 
                  command=self.import_data).pack(pady=10, padx=20, anchor="w")

    # ---------- DATA METHODS ----------

    def load_filters(self):
        """Load categories and areas for filters"""
        try:
            cats = self.api.categories()["meals"]
            areas = self.api.areas()["meals"]
            
            cat_names = [c["strCategory"] for c in cats]
            area_names = [a["strArea"] for a in areas]
            
            self.cat_combo["values"] = ["All"] + cat_names
            self.area_combo["values"] = ["All"] + area_names
            
            self.cat_combo.current(0)
            self.area_combo.current(0)
            
        except Exception as e:
            self.status(f"Failed to load filters: {str(e)}")

    def load_favorites(self):
        """Load favorites from file"""
        try:
            with open("favorites.json", "r") as f:
                self.favorites = json.load(f)
                self.update_favorites_display()
        except FileNotFoundError:
            self.favorites = []

    def save_favorites(self):
        """Save favorites to file"""
        with open("favorites.json", "w") as f:
            json.dump(self.favorites, f)

    # ---------- SEARCH METHODS ----------

    def search_name(self):
        """Search by meal name"""
        query = self.search_var.get().strip()
        if not query:
            messagebox.showwarning("Warning", "Please enter a search term")
            return
        
        try:
            data = self.api.search(query)
            self.display_results(data.get("meals", []))
        except APIError as e:
            messagebox.showerror("Error", str(e))

    def search_by_letter(self, letter):
        """Search meals by first letter"""
        try:
            data = self.api.search_by_first_letter(letter)
            self.display_results(data.get("meals", []))
        except APIError as e:
            messagebox.showerror("Error", str(e))

    def apply_filters(self):
        """Apply category and area filters"""
        category = None if self.cat_var.get() == "All" else self.cat_var.get()
        area = None if self.area_var.get() == "All" else self.area_var.get()
        
        if not category and not area:
            messagebox.showinfo("Info", "Please select at least one filter")
            return
        
        try:
            data = self.api.filter_by_multiple(category=category, area=area)
            self.display_results(data.get("meals", []))
        except APIError as e:
            messagebox.showerror("Error", str(e))

    def show_advanced_search(self):
        """Show advanced search dialog"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Advanced Search")
        dialog.geometry("400x300")
        
        # Add multiple search criteria
        ttk.Label(dialog, text="Advanced Search").pack(pady=10)
        
        # Multiple ingredient search
        ttk.Label(dialog, text="Ingredients (comma-separated):").pack(pady=5)
        ingredient_entry = ttk.Entry(dialog, width=40)
        ingredient_entry.pack(pady=5)
        
        # Category selection
        ttk.Label(dialog, text="Category:").pack(pady=5)
        cat_combo = ttk.Combobox(dialog, state="readonly", values=["Any"] + list(self.cat_combo["values"][1:]))
        cat_combo.pack(pady=5)
        cat_combo.current(0)
        
        # Search button
        def perform_advanced_search():
            # Implement multi-ingredient search logic
            pass
            
        ttk.Button(dialog, text="Search", command=perform_advanced_search).pack(pady=20)

    def random(self):
        """Get random meal"""
        try:
            data = self.api.random()
            self.display_results(data.get("meals", []))
        except APIError as e:
            messagebox.showerror("Error", str(e))

    def display_results(self, meals):
        """Display search results in treeview"""
        self.meals = meals
        
        # Clear current results
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        
        if not meals:
            self.status("No meals found")
            return
        
        for i, meal_data in enumerate(meals, 1):
            meal = Meal(meal_data)
            self.results_tree.insert("", "end", 
                values=(i, meal.name, meal.category, meal.area, f"{meal.prep_time} min"))
        
        self.status(f"Found {len(meals)} meals")

    # ---------- MEAL DISPLAY ----------

    def on_meal_select(self, event):
        """Handle meal selection from treeview"""
        selection = self.results_tree.selection()
        if not selection:
            return
        
        item = self.results_tree.item(selection[0])
        index = int(item["values"][0]) - 1
        
        if 0 <= index < len(self.meals):
            try:
                data = self.api.details(self.meals[index]["idMeal"])["meals"][0]
                self.current_meal = Meal(data)
                self.display_meal_details()
                
                # Start loading image in background
                self.queue_image_load(self.current_meal.image)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load meal details: {str(e)}")

    def display_meal_details(self):
        """Display detailed meal information"""
        if not self.current_meal:
            return
        
        m = self.current_meal
        
        # Update labels
        self.title_label.config(text=m.name)
        self.meta_label.config(text=f"{m.category} • {m.area} • {m.prep_time} min")
        
        # Update ingredients
        self.ingredients_text.delete("1.0", tk.END)
        for ing in m.ingredients:
            self.ingredients_text.insert(tk.END, f"• {ing['name']}: {ing['measure'] or 'to taste'}\n")
        
        # Update instructions
        self.instructions_text.delete("1.0", tk.END)
        self.instructions_text.insert("1.0", m.instructions)
        
        # Check if favorite
        is_favorite = any(fav["id"] == m.id for fav in self.favorites)
        self.favorite_btn_text = "★ Remove Favorite" if is_favorite else "☆ Add Favorite"
        
        self.status(f"Displaying: {m.name}")

    def queue_image_load(self, url):
        """Queue image for background loading"""
        self.image_queue.put(url)

    def start_image_loader(self):
        """Start background image loader thread"""
        def image_loader():
            while True:
                url = self.image_queue.get()
                if url is None:
                    break
                    
                try:
                    if url not in self.image_cache:
                        response = requests.get(url, timeout=10)
                        img = Image.open(BytesIO(response.content))
                        img = img.resize((250, 250), Image.Resampling.LANCZOS)
                        self.image_cache[url] = ImageTk.PhotoImage(img)
                    
                    # Update UI in main thread
                    self.root.after(0, lambda u=url: self.update_image(u))
                    
                except Exception as e:
                    print(f"Failed to load image: {e}")
                
                self.image_queue.task_done()
        
        thread = threading.Thread(target=image_loader, daemon=True)
        thread.start()
        self.threads.append(thread)

    def update_image(self, url):
        """Update image label with loaded image"""
        if url in self.image_cache:
            self.image_label.config(image=self.image_cache[url])

    # ---------- MEAL PLAN METHODS ----------

    def add_to_plan(self):
        """Add current meal to plan"""
        if not self.current_meal:
            messagebox.showwarning("Warning", "No meal selected")
            return
        
        # Show day selection dialog
        dialog = tk.Toplevel(self.root)
        dialog.title("Add to Meal Plan")
        dialog.geometry("300x200")
        
        ttk.Label(dialog, text="Select day:").pack(pady=10)
        
        day_var = tk.StringVar(value="Monday")
        days = list(self.day_frames.keys())
        day_combo = ttk.Combobox(dialog, textvariable=day_var, values=days, state="readonly")
        day_combo.pack(pady=10)
        
        def confirm_add():
            day = day_var.get()
            self.meal_plan.add_meal(self.current_meal, day)
            
            # Update display
            self.day_frames[day].insert(tk.END, self.current_meal.name)
            self.update_plan_summary()
            
            dialog.destroy()
            messagebox.showinfo("Success", f"Added {self.current_meal.name} to {day}")
        
        ttk.Button(dialog, text="Add", command=confirm_add).pack(pady=20)

    def update_plan_summary(self):
        """Update meal plan summary"""
        summary = self.meal_plan.get_nutrition_summary()
        self.summary_text.delete("1.0", tk.END)
        
        self.summary_text.insert(tk.END, "Meal Plan Summary\n")
        self.summary_text.insert(tk.END, "=" * 30 + "\n\n")
        self.summary_text.insert(tk.END, f"Total Meals: {summary['total_meals']}\n")
        self.summary_text.insert(tk.END, f"Total Ingredients: {summary['total_ingredients']}\n")
        self.summary_text.insert(tk.END, f"Average Prep Time: {summary['avg_prep_time']} min\n")
        
        # Update shopping list
        self.update_shopping_list()

    def clear_plan(self):
        """Clear entire meal plan"""
        if messagebox.askyesno("Confirm", "Clear entire meal plan?"):
            self.meal_plan = MealPlan()
            for listbox in self.day_frames.values():
                listbox.delete(0, tk.END)
            self.update_plan_summary()
            self.status("Meal plan cleared")

    def export_plan(self):
        """Export meal plan to file"""
        if not self.meal_plan.meals:
            messagebox.showwarning("Warning", "Meal plan is empty")
            return
        
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("Text files", "*.txt"), ("All files", "*.*")]
        )
        
        if path:
            data = {
                "generated": datetime.now().isoformat(),
                "meals": [meal.to_dict() for meal in self.meal_plan.meals],
                "schedule": {str(k): [m.name for m in v] for k, v in self.meal_plan.schedule.items()}
            }
            
            with open(path, "w") as f:
                json.dump(data, f, indent=2)
            
            messagebox.showinfo("Success", f"Meal plan exported to {path}")

    # ---------- SHOPPING LIST METHODS ----------

    def update_shopping_list(self):
        """Update shopping list display"""
        # Clear current list
        for item in self.shopping_tree.get_children():
            self.shopping_tree.delete(item)
        
        shopping_list = self.meal_plan.generate_shopping_list()
        
        for i, (key, item) in enumerate(shopping_list.items(), 1):
            self.shopping_tree.insert("", "end", values=(item["name"], item["measure"]))

    def export_shopping_list(self, format_type):
        """Export shopping list in various formats"""
        if not self.meal_plan.meals:
            messagebox.showwarning("Warning", "No meals in plan")
            return
        
        shopping_list = self.meal_plan.generate_shopping_list()
        
        if format_type == "txt":
            path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text files", "*.txt")])
            if path:
                with open(path, "w") as f:
                    f.write("Shopping List\n")
                    f.write("=" * 50 + "\n\n")
                    for item in shopping_list.values():
                        f.write(f"{item['name']}: {item['measure']}\n")
        
        elif format_type == "json":
            path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
            if path:
                with open(path, "w") as f:
                    json.dump(shopping_list, f, indent=2)
        
        elif format_type == "pdf":
            # PDF generation would require reportlab library
            messagebox.showinfo("Info", "PDF export requires additional libraries")
            return
        
        messagebox.showinfo("Success", "Shopping list exported")

    def print_shopping_list(self):
        """Print shopping list"""
        # This would integrate with system print dialog
        messagebox.showinfo("Info", "Printing functionality requires OS integration")

    # ---------- FAVORITES METHODS ----------

    def toggle_favorite(self):
        """Toggle favorite status of current meal"""
        if not self.current_meal:
            return
        
        m = self.current_meal
        fav_data = m.to_dict()
        
        # Check if already favorite
        existing_index = next((i for i, f in enumerate(self.favorites) if f["id"] == m.id), None)
        
        if existing_index is not None:
            # Remove favorite
            del self.favorites[existing_index]
            messagebox.showinfo("Info", "Removed from favorites")
        else:
            # Add favorite
            self.favorites.append(fav_data)
            messagebox.showinfo("Info", "Added to favorites")
        
        self.save_favorites()
        self.update_favorites_display()

    def update_favorites_display(self):
        """Update favorites treeview"""
        for item in self.favorites_tree.get_children():
            self.favorites_tree.delete(item)
        
        for i, fav in enumerate(self.favorites, 1):
            self.favorites_tree.insert("", "end", 
                values=(fav["name"], fav["category"], fav["area"], f"{fav.get('prep_time', 'N/A')} min"))

    def on_favorite_select(self, event):
        """Handle favorite selection"""
        selection = self.favorites_tree.selection()
        if not selection:
            return
        
        item = self.favorites_tree.item(selection[0])
        meal_name = item["values"][0]
        
        # Search for and display this meal
        try:
            data = self.api.search(meal_name)
            if data.get("meals"):
                meal_data = data["meals"][0]
                details = self.api.details(meal_data["idMeal"])["meals"][0]
                self.current_meal = Meal(details)
                self.display_meal_details()
                
                # Switch to discover tab
                self.notebook.select(0)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load favorite: {str(e)}")

    def remove_favorite(self):
        """Remove selected favorite"""
        selection = self.favorites_tree.selection()
        if not selection:
            return
        
        item = self.favorites_tree.item(selection[0])
        meal_name = item["values"][0]
        
        self.favorites = [f for f in self.favorites if f["name"] != meal_name]
        self.save_favorites()
        self.update_favorites_display()
        
        messagebox.showinfo("Success", "Removed from favorites")

    def add_favorite_to_plan(self):
        """Add selected favorite to meal plan"""
        selection = self.favorites_tree.selection()
        if not selection:
            return
        
        item = self.favorites_tree.item(selection[0])
        meal_name = item["values"][0]
        
        # Find the favorite
        fav = next((f for f in self.favorites if f["name"] == meal_name), None)
        if not fav:
            return
        
        # Create a simple meal object
        class SimpleMeal:
            def __init__(self, data):
                self.id = data["id"]
                self.name = data["name"]
                self.category = data["category"]
                self.area = data["area"]
                self.ingredients = data.get("ingredients", [])
                self.prep_time = data.get("prep_time", 30)
        
        meal = SimpleMeal(fav)
        self.meal_plan.add_meal(meal)
        self.update_plan_summary()
        
        messagebox.showinfo("Success", f"Added {meal_name} to meal plan")

    def export_favorites(self):
        """Export favorites to file"""
        if not self.favorites:
            messagebox.showwarning("Warning", "No favorites to export")
            return
        
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("Text files", "*.txt")]
        )
        
        if path:
            with open(path, "w") as f:
                json.dump(self.favorites, f, indent=2)
            
            messagebox.showinfo("Success", "Favorites exported")

    # ---------- SETTINGS METHODS ----------

    def clear_image_cache(self):
        """Clear image cache"""
        self.image_cache.clear()
        messagebox.showinfo("Info", "Image cache cleared")

    def export_all_data(self):
        """Export all application data"""
        data = {
            "favorites": self.favorites,
            "meal_plan": {
                "meals": [m.to_dict() for m in self.meal_plan.meals],
                "schedule": self.meal_plan.schedule
            },
            "exported": datetime.now().isoformat()
        }
        
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if path:
            with open(path, "w") as f:
                json.dump(data, f, indent=2)
            
            messagebox.showinfo("Success", "All data exported")

    def import_data(self):
        """Import application data"""
        path = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if path:
            try:
                with open(path, "r") as f:
                    data = json.load(f)
                
                if "favorites" in data:
                    self.favorites = data["favorites"]
                    self.save_favorites()
                    self.update_favorites_display()
                
                messagebox.showinfo("Success", "Data imported successfully")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to import data: {str(e)}")

    # ---------- UTILITY METHODS ----------

    def open_youtube(self):
        """Open YouTube video for current meal"""
        if self.current_meal and self.current_meal.youtube:
            webbrowser.open(self.current_meal.youtube)
        else:
            messagebox.showinfo("Info", "No YouTube link available")

    def status(self, message):
        """Update status bar"""
        self.status_bar.config(text=message)
        print(f"Status: {message}")  # Also log to console

    def on_closing(self):
        """Handle application closing"""
        # Signal image loader threads to stop
        self.image_queue.put(None)
        
        # Wait for threads to finish
        for thread in self.threads:
            thread.join(timeout=1)
        
        self.root.destroy()


# ================= RUN =================

if __name__ == "__main__":
    root = tk.Tk()
    app = MealMaster(root)
    
    # Handle window closing
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    
    root.mainloop()