// Season Awards Scraper: desktop launcher for scraper/scrape_and_upload.py
// Build with build_wpf.bat (.NET Framework compiler, C# 5: no string interpolation, no ?.).
//
// The scraper prints "EMIT:{json}" lines (see emit_event in scrape_and_upload.py); this window
// turns them into the award tiles, the phase stepper and, at the end, a result banner plus a
// Windows notification that says plainly whether the season went online.
//
// Dev aid: ScraperWPF.exe --preview <out.png> <idle|running|blocked|success|local|crash>
// renders the window in that state to a PNG and exits (no scraper is started).

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Media;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Effects;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace SeasonAwardsScraper
{
    public class ScraperApp : Application
    {
        [STAThread]
        public static void Main(string[] args)
        {
            ScraperApp app = new ScraperApp();
            MainWindow window = new MainWindow();
            if (args.Length >= 3 && args[0] == "--preview")
            {
                window.PreparePreview(args[1], args[2]);
            }
            app.Run(window);
        }
    }

    // ===================== THEME =====================
    static class T
    {
        public static readonly Brush Bg = B("#0B0B0D");
        public static readonly Brush Panel = B("#111114");
        public static readonly Brush Card = B("#17171B");
        public static readonly Brush CardHi = B("#1E1E23");
        public static readonly Brush Stroke = B("#26262D");
        public static readonly Brush Gold = B("#D4A84B");
        public static readonly Brush GoldHi = B("#F3D68F");
        public static readonly Brush GoldDim = B("#3A2F17");
        public static readonly Brush Text = B("#F2F2F2");
        public static readonly Brush Muted = B("#8D8D96");
        public static readonly Brush Faint = B("#55555E");
        public static readonly Brush Ok = B("#4ADE80");
        public static readonly Brush OkBg = B("#12251A");
        public static readonly Brush Warn = B("#F5A524");
        public static readonly Brush WarnBg = B("#2A1F0C");
        public static readonly Brush Err = B("#F87171");
        public static readonly Brush ErrBg = B("#2A1214");
        public static readonly Brush Info = B("#60A5FA");
        public static readonly Brush InfoBg = B("#0F1C2E");
        public static readonly FontFamily Ui = new FontFamily("Segoe UI");
        public static readonly FontFamily Mono = new FontFamily("Cascadia Mono, Consolas");

        public static Brush GoldGrad()
        {
            LinearGradientBrush g = new LinearGradientBrush();
            g.StartPoint = new Point(0, 0);
            g.EndPoint = new Point(1, 1);
            g.GradientStops.Add(new GradientStop(C("#F6DC98"), 0));
            g.GradientStops.Add(new GradientStop(C("#D9AE55"), 0.45));
            g.GradientStops.Add(new GradientStop(C("#A97F28"), 1));
            g.Freeze();
            return g;
        }

        public static Color C(string hex) { return (Color)ColorConverter.ConvertFromString(hex); }
        public static Brush B(string hex)
        {
            SolidColorBrush b = new SolidColorBrush(C(hex));
            b.Freeze();
            return b;
        }

        public static TextBlock Txt(string text, double size, FontWeight weight, Brush fg)
        {
            TextBlock t = new TextBlock();
            t.Text = text;
            t.FontSize = size;
            t.FontWeight = weight;
            t.Foreground = fg;
            t.FontFamily = Ui;
            t.TextTrimming = TextTrimming.CharacterEllipsis;
            return t;
        }

        public static Border CardBox(UIElement child, Thickness padding)
        {
            Border b = new Border();
            b.Background = Card;
            b.BorderBrush = Stroke;
            b.BorderThickness = new Thickness(1);
            b.CornerRadius = new CornerRadius(14);
            b.Padding = padding;
            b.Child = child;
            return b;
        }

        public static Ellipse Dot(Brush fill, double size)
        {
            Ellipse e = new Ellipse();
            e.Width = size;
            e.Height = size;
            e.Fill = fill;
            e.VerticalAlignment = VerticalAlignment.Center;
            return e;
        }
    }

    // A flat button drawn with a Border: full control over the look, hover and disabled state
    public class FlatButton : Border
    {
        public event EventHandler Click;
        private TextBlock label;
        private Brush normalBg;
        private Brush hoverBg;
        private bool enabled = true;

        public FlatButton(string text, Brush bg, Brush fg, Brush hover, Brush border)
        {
            normalBg = bg;
            hoverBg = hover;
            Background = bg;
            BorderBrush = border;
            BorderThickness = new Thickness(border == null ? 0 : 1);
            CornerRadius = new CornerRadius(10);
            Padding = new Thickness(16, 9, 16, 9);
            Cursor = Cursors.Hand;
            label = T.Txt(text, 13, FontWeights.SemiBold, fg);
            label.HorizontalAlignment = HorizontalAlignment.Center;
            label.TextTrimming = TextTrimming.None;
            Child = label;
            MouseEnter += delegate { if (enabled) Background = hoverBg; };
            MouseLeave += delegate { Background = normalBg; };
            // Without this the press reaches the title bar, whose DragMove() swallows the click on minimize and close
            MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { e.Handled = true; };
            MouseLeftButtonUp += delegate { if (enabled && Click != null) Click(this, EventArgs.Empty); };
        }

        public string Text { get { return label.Text; } set { label.Text = value; } }
        public Brush LabelBrush { set { label.Foreground = value; } }

        public void SetColors(Brush bg, Brush hover, Brush fg, Brush border)
        {
            normalBg = bg;
            hoverBg = hover;
            Background = bg;
            label.Foreground = fg;
            BorderBrush = border;
            BorderThickness = new Thickness(border == null ? 0 : 1);
        }

        public bool Enabled
        {
            get { return enabled; }
            set
            {
                enabled = value;
                Opacity = value ? 1 : 0.4;
                Cursor = value ? Cursors.Hand : Cursors.Arrow;
                if (!value) Background = normalBg;
            }
        }
    }

    // ===================== AWARD TILE =====================
    public class AwardTile : Border
    {
        public string Code;
        public string AwardName;
        public bool Finished;
        private Ellipse dot;
        private TextBlock info;

        public AwardTile(string code, string name)
        {
            Code = code;
            AwardName = name;
            Background = T.Card;
            BorderBrush = T.Stroke;
            BorderThickness = new Thickness(1);
            CornerRadius = new CornerRadius(10);
            Padding = new Thickness(12, 8, 12, 8);
            Margin = new Thickness(0, 0, 8, 8);

            Grid g = new Grid();
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            dot = T.Dot(T.Faint, 8);
            dot.Margin = new Thickness(0, 0, 10, 0);
            g.Children.Add(dot);

            StackPanel s = new StackPanel();
            s.Children.Add(T.Txt(name, 12.5, FontWeights.SemiBold, T.Text));
            info = T.Txt("In attesa", 11, FontWeights.Normal, T.Faint);
            info.Margin = new Thickness(0, 1, 0, 0);
            s.Children.Add(info);
            Grid.SetColumn(s, 1);
            g.Children.Add(s);
            Child = g;
        }

        public void Reset()
        {
            Finished = false;
            Set(T.Faint, "In attesa", T.Faint, T.Card, T.Stroke);
        }

        public void SetRunning()
        {
            Set(T.Gold, "In corso…", T.GoldHi, T.CardHi, T.GoldDim);
            DoubleAnimation pulse = new DoubleAnimation(1, 0.25, TimeSpan.FromMilliseconds(650));
            pulse.AutoReverse = true;
            pulse.RepeatBehavior = RepeatBehavior.Forever;
            dot.BeginAnimation(UIElement.OpacityProperty, pulse);
        }

        public void SetDone(string text) { Finished = true; Set(T.Ok, text, T.Muted, T.Card, T.Stroke); }
        public void SetEmpty(string text) { Finished = true; Set(T.Warn, text, T.Warn, T.Card, T.Stroke); }
        public void SetFailed(string text) { Finished = true; Set(T.Err, text, T.Err, T.ErrBg, T.Stroke); }

        private void Set(Brush dotFill, string text, Brush textFg, Brush bg, Brush border)
        {
            dot.BeginAnimation(UIElement.OpacityProperty, null);
            dot.Opacity = 1;
            dot.Fill = dotFill;
            info.Text = text;
            info.Foreground = textFg;
            Background = bg;
            BorderBrush = border;
        }
    }

    // ===================== PHASE STEP =====================
    public class PhaseStep : StackPanel
    {
        private Border badge;
        private TextBlock number;
        private TextBlock label;
        public string State = "idle";

        public PhaseStep(int index, string text)
        {
            Orientation = Orientation.Horizontal;
            Margin = new Thickness(0, 0, 14, 0);
            badge = new Border();
            badge.Width = 22;
            badge.Height = 22;
            badge.CornerRadius = new CornerRadius(11);
            badge.BorderThickness = new Thickness(1.5);
            number = T.Txt(index.ToString(), 11, FontWeights.Bold, T.Muted);
            number.HorizontalAlignment = HorizontalAlignment.Center;
            number.VerticalAlignment = VerticalAlignment.Center;
            number.TextTrimming = TextTrimming.None;
            badge.Child = number;
            Children.Add(badge);
            label = T.Txt(text, 12, FontWeights.SemiBold, T.Muted);
            label.Margin = new Thickness(7, 0, 0, 0);
            label.VerticalAlignment = VerticalAlignment.Center;
            Children.Add(label);
            Set("idle");
        }

        public void Set(string state)
        {
            State = state;
            Brush stroke = T.Faint, fill = Brushes.Transparent, fg = T.Muted, lbl = T.Muted;
            string glyph = null;
            if (state == "running") { stroke = T.Gold; fg = T.GoldHi; lbl = T.Text; }
            else if (state == "done") { stroke = T.Ok; fill = T.OkBg; fg = T.Ok; lbl = T.Text; glyph = "✓"; }
            else if (state == "warn") { stroke = T.Warn; fill = T.WarnBg; fg = T.Warn; lbl = T.Warn; glyph = "!"; }
            else if (state == "error") { stroke = T.Err; fill = T.ErrBg; fg = T.Err; lbl = T.Err; glyph = "✕"; }
            else if (state == "skipped") { stroke = T.Faint; fg = T.Faint; lbl = T.Faint; glyph = "–"; }
            badge.BorderBrush = stroke;
            badge.Background = fill;
            number.Foreground = fg;
            if (glyph != null) number.Text = glyph; else number.Text = number.Tag as string ?? number.Text;
            label.Foreground = lbl;
        }

        public void SetIndexText(string s) { number.Tag = s; number.Text = s; }
    }

    // ===================== MAIN WINDOW =====================
    public class MainWindow : Window
    {
        // --- data ---
        private static readonly string[] Awards = {
            "venice", "cannes", "gotham", "nyfcc", "nbr", "afi", "bifa", "lafca", "astra", "gg",
            "critics", "annie", "dga", "pga", "adg", "bafta", "wga", "spirit", "sag", "oscar"
        };
        private static readonly Dictionary<string, string> Names = new Dictionary<string, string> {
            {"oscar", "Oscar"}, {"gg", "Golden Globes"}, {"bafta", "BAFTA"}, {"sag", "SAG / Actor Awards"},
            {"critics", "Critics' Choice"}, {"afi", "AFI"}, {"nbr", "NBR"}, {"venice", "Venezia"},
            {"cannes", "Cannes"}, {"annie", "Annie"}, {"dga", "DGA"}, {"pga", "PGA"},
            {"lafca", "LAFCA"}, {"nyfcc", "NYFCC"}, {"wga", "WGA"}, {"adg", "ADG"},
            {"gotham", "Gotham"}, {"astra", "Astra"}, {"spirit", "Spirit"}, {"bifa", "BIFA"}
        };
        private const string SiteUrl = "https://rc0002.github.io/Season_Awards/";

        private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
        private readonly int seasonEnd;
        private string seasonKey;

        private Dictionary<string, AwardTile> tiles = new Dictionary<string, AwardTile>();
        private PhaseStep stepScrape, stepQuality, stepAnalysis, stepTmdb, stepUpload;
        private List<string> qualityIssues = new List<string>();
        private List<string> failedAwards = new List<string>();
        private List<string> uploadedSeasons = new List<string>();
        private List<string> unchangedSeasons = new List<string>();
        private List<string> notUploaded = new List<string>();
        private List<string> stderrTail = new List<string>();
        private string finishMode = null;
        private bool finished;
        private int stepsDone, stepsTotal;

        // --- process ---
        private Process proc;
        private bool running;
        private bool stoppedByUser;
        private string runMode = "full";
        private DateTime startedAt;
        private DispatcherTimer clock;
        private StreamWriter logFile;
        private string logPath;

        // --- controls ---
        private Border rootBorder;
        private FlatButton[] modeButtons;
        private TextBlock modeHint;
        private FlatButton runBtn, stopBtn;
        private TextBlock statusText, elapsedText, pctText;
        private ColumnDefinition progFill, progRest;
        private Border banner;
        private StackPanel bannerBody;
        private FlatButton[] tabButtons;
        private UIElement[] tabPanels;
        private Grid summaryGrid;
        private TextBlock summaryNote;
        private RichTextBox logBox;
        private Paragraph logPara;
        private System.Windows.Forms.NotifyIcon tray;

        public MainWindow()
        {
            seasonEnd = DateTime.Now.Month >= 9 ? DateTime.Now.Year + 1 : DateTime.Now.Year;   // keep in sync with scrapers/__init__.py
            seasonKey = (seasonEnd - 1) + "_" + seasonEnd;

            Title = "Season Awards Scraper";
            Width = 1240;
            Height = 820;
            MinWidth = 1100;
            MinHeight = 700;
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = Brushes.Transparent;
            ResizeMode = ResizeMode.CanResizeWithGrip;
            WindowStartupLocation = WindowStartupLocation.CenterScreen;
            FontFamily = T.Ui;
            try { Resources.MergedDictionaries.Add((ResourceDictionary)XamlReader.Parse(ScrollBarXaml)); } catch { }
            try { Icon = new BitmapImage(new Uri(System.IO.Path.Combine(root, "favicon.ico"))); } catch { }

            BuildUi();
            LoadSummary();
            SetMode("full");
            ShowIdleBanner();

            clock = new DispatcherTimer();
            clock.Interval = TimeSpan.FromSeconds(1);
            clock.Tick += delegate { UpdateElapsed(); };

            Closing += OnClosing;
        }

        // Thin dark scroll bars for the whole window (the default ones are light grey)
        private const string ScrollBarXaml =
            "<ResourceDictionary xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'>" +
            "<Style x:Key='SbThumb' TargetType='Thumb'><Setter Property='Template'><Setter.Value><ControlTemplate TargetType='Thumb'>" +
            "<Border x:Name='b' CornerRadius='4' Background='#34343C'/>" +
            "<ControlTemplate.Triggers><Trigger Property='IsMouseOver' Value='True'><Setter TargetName='b' Property='Background' Value='#6B5A33'/></Trigger>" +
            "<Trigger Property='IsDragging' Value='True'><Setter TargetName='b' Property='Background' Value='#D4A84B'/></Trigger></ControlTemplate.Triggers>" +
            "</ControlTemplate></Setter.Value></Setter></Style>" +
            "<Style TargetType='ScrollBar'><Setter Property='Width' Value='10'/><Setter Property='MinWidth' Value='10'/><Setter Property='Background' Value='Transparent'/>" +
            "<Setter Property='Template'><Setter.Value><ControlTemplate TargetType='ScrollBar'>" +
            "<Track x:Name='PART_Track' IsDirectionReversed='True'><Track.Thumb><Thumb Style='{StaticResource SbThumb}' Margin='2'/></Track.Thumb></Track>" +
            "</ControlTemplate></Setter.Value></Setter>" +
            "<Style.Triggers><Trigger Property='Orientation' Value='Horizontal'>" +
            "<Setter Property='Width' Value='Auto'/><Setter Property='MinWidth' Value='0'/><Setter Property='Height' Value='10'/><Setter Property='MinHeight' Value='10'/>" +
            "<Setter Property='Template'><Setter.Value><ControlTemplate TargetType='ScrollBar'>" +
            "<Track x:Name='PART_Track' IsDirectionReversed='False'><Track.Thumb><Thumb Style='{StaticResource SbThumb}' Margin='2'/></Track.Thumb></Track>" +
            "</ControlTemplate></Setter.Value></Setter></Trigger></Style.Triggers></Style>" +
            "</ResourceDictionary>";

        // ---------------------------------------------------------------- UI
        private void BuildUi()
        {
            rootBorder = new Border();
            rootBorder.Background = T.Bg;
            rootBorder.BorderBrush = T.Stroke;
            rootBorder.BorderThickness = new Thickness(1);
            rootBorder.CornerRadius = new CornerRadius(18);
            rootBorder.Margin = new Thickness(10);
            DropShadowEffect shadow = new DropShadowEffect();
            shadow.BlurRadius = 24;
            shadow.ShadowDepth = 0;
            shadow.Opacity = 0.6;
            shadow.Color = Colors.Black;
            rootBorder.Effect = shadow;

            Grid main = new Grid();
            main.RowDefinitions.Add(new RowDefinition { Height = new GridLength(56) });
            main.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            main.Children.Add(BuildTitleBar());

            Grid body = new Grid();
            body.Margin = new Thickness(20, 4, 20, 20);
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(560) });
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(20) });
            body.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            Grid.SetRow(body, 1);
            main.Children.Add(body);

            UIElement left = BuildLeft();
            body.Children.Add(left);
            UIElement right = BuildRight();
            Grid.SetColumn(right, 2);
            body.Children.Add(right);

            rootBorder.Child = main;
            Content = rootBorder;
        }

        private UIElement BuildTitleBar()
        {
            Grid bar = new Grid();
            bar.Background = Brushes.Transparent;
            bar.Margin = new Thickness(20, 0, 10, 0);
            bar.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e) { if (e.ClickCount == 1) DragMove(); };

            StackPanel brand = new StackPanel();
            brand.Orientation = Orientation.Horizontal;
            brand.VerticalAlignment = VerticalAlignment.Center;
            Border logo = new Border();
            logo.Width = 30;
            logo.Height = 30;
            logo.CornerRadius = new CornerRadius(9);
            // The app icon itself (same as the site's home-screen icon); gold "SA" if it is missing
            string iconPng = System.IO.Path.Combine(root, "icon-192.png");
            if (File.Exists(iconPng))
            {
                BitmapImage bi = new BitmapImage();
                bi.BeginInit();
                bi.UriSource = new Uri(iconPng);
                bi.DecodePixelWidth = 64;
                bi.CacheOption = BitmapCacheOption.OnLoad;
                bi.EndInit();
                logo.Background = new ImageBrush(bi);
            }
            else
            {
                logo.Background = T.GoldGrad();
                TextBlock sa = T.Txt("SA", 12, FontWeights.Bold, T.B("#15110A"));
                sa.HorizontalAlignment = HorizontalAlignment.Center;
                sa.VerticalAlignment = VerticalAlignment.Center;
                sa.TextTrimming = TextTrimming.None;
                logo.Child = sa;
            }
            brand.Children.Add(logo);
            TextBlock title = T.Txt("Season Awards", 16, FontWeights.Bold, T.GoldHi);
            title.Margin = new Thickness(12, 0, 6, 0);
            title.VerticalAlignment = VerticalAlignment.Center;
            brand.Children.Add(title);
            TextBlock sub = T.Txt("Scraper", 16, FontWeights.Normal, T.Muted);
            sub.VerticalAlignment = VerticalAlignment.Center;
            brand.Children.Add(sub);
            Border chip = new Border();
            chip.Margin = new Thickness(14, 0, 0, 0);
            chip.Padding = new Thickness(10, 3, 10, 4);
            chip.CornerRadius = new CornerRadius(999);
            chip.BorderBrush = T.GoldDim;
            chip.BorderThickness = new Thickness(1);
            chip.VerticalAlignment = VerticalAlignment.Center;
            chip.Child = T.Txt("Stagione " + (seasonEnd - 1) + "/" + (seasonEnd % 100).ToString("00"), 12, FontWeights.SemiBold, T.GoldHi);
            brand.Children.Add(chip);
            bar.Children.Add(brand);

            StackPanel winBtns = new StackPanel();
            winBtns.Orientation = Orientation.Horizontal;
            winBtns.HorizontalAlignment = HorizontalAlignment.Right;
            winBtns.VerticalAlignment = VerticalAlignment.Center;
            FlatButton min = new FlatButton("—", Brushes.Transparent, T.Muted, T.CardHi, null);
            min.Padding = new Thickness(14, 6, 14, 8);
            min.Click += delegate { WindowState = WindowState.Minimized; };
            FlatButton close = new FlatButton("✕", Brushes.Transparent, T.Muted, T.ErrBg, null);
            close.Padding = new Thickness(14, 6, 14, 8);
            close.Click += delegate { Close(); };
            winBtns.Children.Add(min);
            winBtns.Children.Add(close);
            bar.Children.Add(winBtns);
            return bar;
        }

        private UIElement BuildLeft()
        {
            DockPanel left = new DockPanel();
            left.LastChildFill = true;

            // ---- Run card
            StackPanel run = new StackPanel();
            run.Children.Add(T.Txt("Cosa vuoi fare?", 12, FontWeights.SemiBold, T.Muted));

            Border seg = new Border();
            seg.Margin = new Thickness(0, 8, 0, 0);
            seg.Background = T.Panel;
            seg.CornerRadius = new CornerRadius(12);
            seg.Padding = new Thickness(4);
            UniformGrid segGrid = new UniformGrid();
            segGrid.Columns = 3;
            string[][] modes = {
                new[] { "full", "Scraping + upload" },
                new[] { "local", "Solo locale" },
                new[] { "upload", "Solo upload" }
            };
            modeButtons = new FlatButton[3];
            for (int i = 0; i < 3; i++)
            {
                string m = modes[i][0];
                FlatButton b = new FlatButton(modes[i][1], Brushes.Transparent, T.Muted, T.CardHi, null);
                b.Padding = new Thickness(8, 8, 8, 8);
                b.Tag = m;
                b.Click += delegate { if (!running) SetMode(m); };
                modeButtons[i] = b;
                segGrid.Children.Add(b);
            }
            seg.Child = segGrid;
            run.Children.Add(seg);

            modeHint = T.Txt("", 12, FontWeights.Normal, T.Muted);
            modeHint.TextWrapping = TextWrapping.Wrap;
            modeHint.TextTrimming = TextTrimming.None;
            modeHint.Margin = new Thickness(2, 10, 0, 0);
            run.Children.Add(modeHint);

            Grid actions = new Grid();
            actions.Margin = new Thickness(0, 14, 0, 0);
            actions.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            actions.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            runBtn = new FlatButton("▶  Avvia", T.GoldGrad(), T.B("#15110A"), T.B("#E9C46A"), null);
            runBtn.Padding = new Thickness(16, 12, 16, 12);
            runBtn.Click += delegate { StartRun(runMode, false); };
            actions.Children.Add(runBtn);
            stopBtn = new FlatButton("Stop", Brushes.Transparent, T.Err, T.ErrBg, T.B("#5A2328"));
            stopBtn.Padding = new Thickness(18, 12, 18, 12);
            stopBtn.Margin = new Thickness(10, 0, 0, 0);
            stopBtn.Enabled = false;
            stopBtn.Click += delegate { StopRun(); };
            Grid.SetColumn(stopBtn, 1);
            actions.Children.Add(stopBtn);
            run.Children.Add(actions);

            // progress
            Grid progRow = new Grid();
            progRow.Margin = new Thickness(0, 16, 0, 6);
            progRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            progRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            statusText = T.Txt("Pronto", 12.5, FontWeights.SemiBold, T.Text);
            progRow.Children.Add(statusText);
            StackPanel right = new StackPanel();
            right.Orientation = Orientation.Horizontal;
            elapsedText = T.Txt("", 12, FontWeights.Normal, T.Muted);
            elapsedText.Margin = new Thickness(0, 0, 10, 0);
            pctText = T.Txt("0%", 12, FontWeights.SemiBold, T.GoldHi);
            right.Children.Add(elapsedText);
            right.Children.Add(pctText);
            Grid.SetColumn(right, 1);
            progRow.Children.Add(right);
            run.Children.Add(progRow);

            Border track = new Border();
            track.Height = 6;
            track.CornerRadius = new CornerRadius(3);
            track.Background = T.Panel;
            track.ClipToBounds = true;
            Grid trackGrid = new Grid();
            progFill = new ColumnDefinition { Width = new GridLength(0, GridUnitType.Star) };
            progRest = new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) };
            trackGrid.ColumnDefinitions.Add(progFill);
            trackGrid.ColumnDefinitions.Add(progRest);
            Border fill = new Border();
            fill.CornerRadius = new CornerRadius(3);
            fill.Background = T.GoldGrad();
            trackGrid.Children.Add(fill);
            track.Child = trackGrid;
            run.Children.Add(track);

            // phases
            WrapPanel phases = new WrapPanel();
            phases.Margin = new Thickness(0, 16, 0, 0);
            stepScrape = new PhaseStep(1, "Scraping");
            stepQuality = new PhaseStep(2, "Qualità");
            stepAnalysis = new PhaseStep(3, "Analisi");
            stepTmdb = new PhaseStep(4, "Immagini");
            stepUpload = new PhaseStep(5, "Upload");
            PhaseStep[] all = { stepScrape, stepQuality, stepAnalysis, stepTmdb, stepUpload };
            for (int i = 0; i < all.Length; i++) { all[i].SetIndexText((i + 1).ToString()); phases.Children.Add(all[i]); }
            run.Children.Add(phases);

            Border runCard = T.CardBox(run, new Thickness(20, 18, 20, 18));
            DockPanel.SetDock(runCard, Dock.Top);
            left.Children.Add(runCard);

            // ---- Award tiles
            StackPanel awardsHead = new StackPanel();
            awardsHead.Orientation = Orientation.Horizontal;
            awardsHead.Margin = new Thickness(4, 18, 0, 10);
            awardsHead.Children.Add(T.Txt("Premi", 14, FontWeights.SemiBold, T.Text));
            TextBlock order = T.Txt("in ordine di calendario", 12, FontWeights.Normal, T.Faint);
            order.Margin = new Thickness(8, 1, 0, 0);
            order.VerticalAlignment = VerticalAlignment.Center;
            awardsHead.Children.Add(order);
            DockPanel.SetDock(awardsHead, Dock.Top);
            left.Children.Add(awardsHead);

            UniformGrid grid = new UniformGrid();
            grid.Columns = 2;
            foreach (string code in Awards)
            {
                AwardTile tile = new AwardTile(code, Names[code]);
                tiles[code] = tile;
                grid.Children.Add(tile);
            }
            ScrollViewer sv = new ScrollViewer();
            sv.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            sv.Content = grid;
            left.Children.Add(sv);
            return left;
        }

        private UIElement BuildRight()
        {
            DockPanel right = new DockPanel();

            // ---- Result banner (always on top of the right column)
            banner = new Border();
            banner.CornerRadius = new CornerRadius(14);
            banner.BorderThickness = new Thickness(1);
            banner.Padding = new Thickness(20, 16, 20, 16);
            bannerBody = new StackPanel();
            banner.Child = bannerBody;
            DockPanel.SetDock(banner, Dock.Top);
            right.Children.Add(banner);

            // ---- Tabs
            Border tabBar = new Border();
            tabBar.Margin = new Thickness(0, 16, 0, 10);
            tabBar.HorizontalAlignment = HorizontalAlignment.Left;
            tabBar.Background = T.Panel;
            tabBar.CornerRadius = new CornerRadius(12);
            tabBar.Padding = new Thickness(4);
            StackPanel tabRow = new StackPanel();
            tabRow.Orientation = Orientation.Horizontal;
            string[] tabNames = { "Resoconto stagione", "Log" };
            tabButtons = new FlatButton[tabNames.Length];
            for (int i = 0; i < tabNames.Length; i++)
            {
                int idx = i;
                FlatButton b = new FlatButton(tabNames[i], Brushes.Transparent, T.Muted, T.CardHi, null);
                b.Padding = new Thickness(14, 7, 14, 7);
                b.Click += delegate { ShowTab(idx); };
                tabButtons[i] = b;
                tabRow.Children.Add(b);
            }
            tabBar.Child = tabRow;
            DockPanel.SetDock(tabBar, Dock.Top);
            right.Children.Add(tabBar);

            Grid panels = new Grid();
            right.Children.Add(panels);

            // Summary panel
            DockPanel summary = new DockPanel();
            summaryNote = T.Txt("", 12, FontWeights.Normal, T.Muted);
            summaryNote.Margin = new Thickness(4, 0, 0, 8);
            DockPanel.SetDock(summaryNote, Dock.Top);
            summary.Children.Add(summaryNote);
            summaryGrid = new Grid();
            ScrollViewer ssv = new ScrollViewer();
            ssv.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            ssv.Content = summaryGrid;
            Border summaryCard = T.CardBox(ssv, new Thickness(16, 12, 16, 12));
            summary.Children.Add(summaryCard);
            panels.Children.Add(summary);

            // Log panel
            DockPanel log = new DockPanel();
            StackPanel logActions = new StackPanel();
            logActions.Orientation = Orientation.Horizontal;
            logActions.Margin = new Thickness(0, 0, 0, 8);
            FlatButton copy = new FlatButton("Copia log", T.Card, T.Text, T.CardHi, T.Stroke);
            copy.Padding = new Thickness(12, 6, 12, 6);
            copy.Click += delegate { CopyLog(); };
            FlatButton folder = new FlatButton("Apri cartella log", T.Card, T.Text, T.CardHi, T.Stroke);
            folder.Padding = new Thickness(12, 6, 12, 6);
            folder.Margin = new Thickness(8, 0, 0, 0);
            folder.Click += delegate { OpenPath(System.IO.Path.Combine(root, "logs"), false); };
            logActions.Children.Add(copy);
            logActions.Children.Add(folder);
            DockPanel.SetDock(logActions, Dock.Top);
            log.Children.Add(logActions);

            logBox = new RichTextBox();
            logBox.IsReadOnly = true;
            logBox.Background = T.Panel;
            logBox.Foreground = T.Muted;
            logBox.BorderThickness = new Thickness(0);
            logBox.FontFamily = T.Mono;
            logBox.FontSize = 11.5;
            logBox.Padding = new Thickness(10);
            logBox.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            FlowDocument doc = new FlowDocument();
            doc.PagePadding = new Thickness(0);
            doc.PageWidth = 4000;   // no wrapping: long lines scroll sideways
            logPara = new Paragraph();
            logPara.LineHeight = 16;
            doc.Blocks.Add(logPara);
            logBox.Document = doc;
            logBox.HorizontalScrollBarVisibility = ScrollBarVisibility.Auto;
            Border logCard = new Border();
            logCard.CornerRadius = new CornerRadius(14);
            logCard.ClipToBounds = true;
            logCard.BorderBrush = T.Stroke;
            logCard.BorderThickness = new Thickness(1);
            logCard.Background = T.Panel;
            logCard.Child = logBox;
            log.Children.Add(logCard);
            panels.Children.Add(log);

            tabPanels = new UIElement[] { summary, log };
            ShowTab(0);
            return right;
        }

        private void ShowTab(int idx)
        {
            for (int i = 0; i < tabPanels.Length; i++)
            {
                bool on = i == idx;
                tabPanels[i].Visibility = on ? Visibility.Visible : Visibility.Collapsed;
                tabButtons[i].SetColors(on ? T.CardHi : Brushes.Transparent, T.CardHi, on ? T.GoldHi : T.Muted, null);
            }
        }

        private void SetMode(string mode)
        {
            runMode = mode;
            foreach (FlatButton b in modeButtons)
            {
                bool on = (string)b.Tag == mode;
                b.SetColors(on ? T.CardHi : Brushes.Transparent, T.CardHi, on ? T.GoldHi : T.Muted, on ? T.GoldDim : null);
            }
            if (mode == "full")
                modeHint.Text = "Scarica i premi della stagione in corso, controlla i dati e li carica su Firebase: il sito si aggiorna.";
            else if (mode == "local")
                modeHint.Text = "Scarica e salva i file sul PC senza caricare niente (nemmeno analysis.json). Utile per controllare prima di pubblicare.";
            else
                modeHint.Text = "Carica su Firebase i file già presenti sul PC, senza scaricare niente. Attenzione: non rifà i controlli di qualità.";
            runBtn.Text = mode == "upload" ? "⇪  Carica su Firebase" : "▶  Avvia";
        }

        // ---------------------------------------------------------------- RUN
        private void StartRun(string mode, bool force)
        {
            if (running) return;
            running = true;
            stoppedByUser = false;
            runMode = mode;
            finished = false;
            finishMode = null;
            qualityIssues.Clear();
            failedAwards.Clear();
            uploadedSeasons.Clear();
            unchangedSeasons.Clear();
            notUploaded.Clear();
            stderrTail.Clear();
            foreach (AwardTile t in tiles.Values) t.Reset();
            foreach (PhaseStep p in new[] { stepScrape, stepQuality, stepAnalysis, stepTmdb, stepUpload }) p.Set("idle");
            if (mode == "upload")
            {
                stepScrape.Set("skipped"); stepQuality.Set("skipped"); stepTmdb.Set("skipped");
                stepsTotal = 2;
            }
            else stepsTotal = Awards.Length + 3;
            stepsDone = 0;
            SetProgress(0);
            logPara.Inlines.Clear();
            OpenLogFile(mode);

            runBtn.Enabled = false;
            stopBtn.Enabled = true;
            foreach (FlatButton b in modeButtons) b.Enabled = false;
            startedAt = DateTime.Now;
            clock.Start();
            UpdateElapsed();
            statusText.Text = mode == "upload" ? "Caricamento su Firebase…" : "Avvio dello scraper…";
            ShowRunningBanner(mode);

            string args = "-u scraper/scrape_and_upload.py";
            if (mode == "local") args += " --local-only";
            if (mode == "upload") args += " --upload-only";
            if (force) args += " --force";
            AppendLog("$ py " + args, T.GoldHi);

            Thread t2 = new Thread(delegate () { RunProcess(args); });
            t2.IsBackground = true;
            t2.Start();
        }

        private void RunProcess(string args)
        {
            int exitCode = -1;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("py", args);
                psi.WorkingDirectory = root;
                psi.UseShellExecute = false;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                psi.CreateNoWindow = true;
                psi.StandardOutputEncoding = Encoding.UTF8;
                psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                proc = new Process();
                proc.StartInfo = psi;
                proc.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) OnLine(e.Data, false); };
                proc.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) OnLine(e.Data, true); };
                proc.Start();
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();
                proc.WaitForExit();
                exitCode = proc.ExitCode;
            }
            catch (Exception ex)
            {
                string msg = ex.Message;
                Dispatcher.BeginInvoke(new Action(delegate {
                    AppendLog("Impossibile avviare Python (py): " + msg, T.Err);
                    stderrTail.Add("Impossibile avviare Python (comando 'py'): " + msg);
                }));
            }
            int code = exitCode;
            Dispatcher.BeginInvoke(new Action(delegate { OnProcessExit(code); }));
        }

        private void OnLine(string line, bool isErr)
        {
            Dispatcher.BeginInvoke(new Action(delegate {
                if (line.StartsWith("EMIT:")) { HandleEvent(line.Substring(5)); return; }
                if (isErr)
                {
                    stderrTail.Add(line);
                    if (stderrTail.Count > 12) stderrTail.RemoveAt(0);
                }
                Brush color = T.Muted;
                if (isErr || line.Contains("❌") || line.Contains("Traceback") || line.Contains("Error")) color = T.Err;
                else if (line.Contains("⚠") || line.Contains("NOT UPLOADED") || line.Contains("blocked")) color = T.Warn;
                else if (line.Contains("✓") || line.Contains("✅")) color = T.Ok;
                else if (line.Contains("====")) color = T.Faint;
                AppendLog(line, color);
            }));
        }

        private void StopRun()
        {
            if (proc != null)
            {
                try { if (!proc.HasExited) proc.Kill(); } catch { }
            }
            stoppedByUser = true;
            AppendLog("— Interrotto dall'utente —", T.Warn);
        }

        private void OnProcessExit(int exitCode)
        {
            running = false;
            clock.Stop();
            UpdateElapsed();
            runBtn.Enabled = true;
            stopBtn.Enabled = false;
            foreach (FlatButton b in modeButtons) b.Enabled = true;
            foreach (AwardTile t in tiles.Values) if (!t.Finished && runMode != "upload") t.SetEmpty("Non completato");
            CloseLogFile();
            LoadSummary();
            if (!finished && stoppedByUser)
            {
                statusText.Text = "Interrotto";
                SetBanner(T.Card, T.Stroke, T.Muted, "Interrotto", "Scraping interrotto",
                          "Hai fermato lo scraper: niente è stato caricato su Firebase. I file già scritti sul PC possono essere incompleti.");
            }
            else if (!finished)
            {
                statusText.Text = "Interrotto da un errore";
                ShowCrashBanner(exitCode);
                Notify("Scraper interrotto", "Lo scraper si è fermato prima della fine: niente è stato caricato. Guarda il log.", System.Windows.Forms.ToolTipIcon.Error, false);
            }
        }

        // ---------------------------------------------------------------- EVENTS
        private void HandleEvent(string json)
        {
            Dictionary<string, object> e;
            try { e = new JavaScriptSerializer().DeserializeObject(json) as Dictionary<string, object>; }
            catch { return; }
            if (e == null) return;
            string type = S(e, "type");

            if (type == "start_pipeline")
            {
                if (runMode != "upload") { stepScrape.Set("running"); statusText.Text = "Scraping dei premi…"; }
            }
            else if (type == "award_start")
            {
                string award = S(e, "award");
                if (award == "gen_analysis")
                {
                    if (runMode != "upload")
                    {
                        stepScrape.Set(failedAwards.Count > 0 ? "warn" : "done");
                        stepQuality.Set(qualityIssues.Count > 0 ? "warn" : "done");
                    }
                    stepAnalysis.Set("running");
                    statusText.Text = "Generazione di analysis.json…";
                }
                else if (tiles.ContainsKey(award))
                {
                    tiles[award].SetRunning();
                    statusText.Text = Names[award] + "…";
                }
            }
            else if (type == "award_finish")
            {
                string award = S(e, "award");
                bool ok = e.ContainsKey("success") && e["success"] is bool && (bool)e["success"];
                if (award == "gen_analysis")
                {
                    stepAnalysis.Set(ok ? "done" : "error");
                    Advance();
                }
                else if (tiles.ContainsKey(award))
                {
                    if (ok)
                    {
                        Dictionary<string, object> st = e.ContainsKey("stats") ? e["stats"] as Dictionary<string, object> : null;
                        int film = N(st, "best-film"), dir = N(st, "best-director"), act = N(st, "best-actor") + N(st, "best-actress");
                        if (film + dir + act == 0) tiles[award].SetEmpty("Nessun dato (ancora non assegnato?)");
                        else tiles[award].SetDone(Counts(film, dir, act));
                    }
                    else
                    {
                        string err = S(e, "error");
                        if (err == "Year not mapped" || err == "Not in map") tiles[award].SetEmpty("Non previsto per questa stagione");
                        else if (err == "Empty result") tiles[award].SetEmpty("Nessun dato (non ancora annunciato?)");
                        else { tiles[award].SetFailed(string.IsNullOrEmpty(err) ? "Errore" : err); failedAwards.Add(Names[award]); }
                    }
                    Advance();
                }
            }
            else if (type == "quality_issues")
            {
                object[] issues = e.ContainsKey("issues") ? e["issues"] as object[] : null;
                if (issues != null) foreach (object o in issues) qualityIssues.Add(Convert.ToString(o));
                stepQuality.Set("warn");
            }
            else if (type == "tmdb_start")
            {
                stepTmdb.Set("running");
                statusText.Text = "Immagini da TMDB…";
            }
            else if (type == "tmdb_finish")
            {
                stepTmdb.Set("done");
                Advance();
            }
            else if (type == "upload_start")
            {
                stepUpload.Set("running");
                statusText.Text = "Caricamento su Firebase…";
            }
            else if (type == "upload_year")
            {
                string key = S(e, "year_key"), status = S(e, "status");
                if (status == "uploaded") uploadedSeasons.Add(key);
                else if (status == "unchanged") unchangedSeasons.Add(key);
            }
            else if (type == "upload_skipped")
            {
                stepUpload.Set("skipped");
            }
            else if (type == "pipeline_finish")
            {
                finished = true;
                finishMode = S(e, "mode");
                object[] nu = e.ContainsKey("not_uploaded") ? e["not_uploaded"] as object[] : null;
                if (nu != null) foreach (object o in nu) notUploaded.Add(Convert.ToString(o));
                SetProgress(1);
                Finish();
            }
        }

        private void Finish()
        {
            string season = SeasonLabel(seasonKey);
            if (notUploaded.Count > 0)
            {
                stepUpload.Set("error");
                statusText.Text = "Finito: stagione NON caricata";
                ShowBlockedBanner();
                Notify("Stagione " + string.Join(", ", notUploaded.Select(SeasonLabel).ToArray()) + " NON caricata",
                       "Il sito mostra ancora i dati vecchi. " + (qualityIssues.Count > 0 ? qualityIssues[0] : "Upload non riuscito."),
                       System.Windows.Forms.ToolTipIcon.Warning, false);
            }
            else if (finishMode == "local-only" || finishMode == "no-upload")
            {
                statusText.Text = "Finito: dati salvati solo sul PC";
                ShowLocalBanner();
                Notify("Scraping finito (solo locale)", "Dati salvati sul PC, niente caricato su Firebase.", System.Windows.Forms.ToolTipIcon.Info, true);
            }
            else
            {
                stepUpload.Set("done");
                statusText.Text = uploadedSeasons.Count > 0 ? "Finito: caricato su Firebase" : "Finito: nessuna modifica";
                ShowSuccessBanner();
                Notify(uploadedSeasons.Count > 0 ? "Stagione " + season + " caricata" : "Nessuna modifica",
                       uploadedSeasons.Count > 0 ? "Il sito mostra i dati nuovi." : "Firebase era già aggiornato.",
                       System.Windows.Forms.ToolTipIcon.Info, true);
            }
        }

        // ---------------------------------------------------------------- BANNERS
        private void SetBanner(Brush bg, Brush border, Brush accent, string kicker, string title, string body)
        {
            banner.Background = bg;
            banner.BorderBrush = border;
            bannerBody.Children.Clear();
            StackPanel head = new StackPanel();
            head.Orientation = Orientation.Horizontal;
            head.Children.Add(T.Dot(accent, 10));
            TextBlock k = T.Txt(kicker.ToUpper(), 11, FontWeights.Bold, accent);
            k.Margin = new Thickness(8, 0, 0, 0);
            k.VerticalAlignment = VerticalAlignment.Center;
            head.Children.Add(k);
            bannerBody.Children.Add(head);
            TextBlock t = T.Txt(title, 20, FontWeights.Bold, T.Text);
            t.Margin = new Thickness(0, 6, 0, 0);
            t.TextWrapping = TextWrapping.Wrap;
            t.TextTrimming = TextTrimming.None;
            bannerBody.Children.Add(t);
            if (!string.IsNullOrEmpty(body))
            {
                TextBlock b = T.Txt(body, 13, FontWeights.Normal, T.Muted);
                b.Margin = new Thickness(0, 4, 0, 0);
                b.TextWrapping = TextWrapping.Wrap;
                b.TextTrimming = TextTrimming.None;
                bannerBody.Children.Add(b);
            }
        }

        private void AddBannerList(IEnumerable<string> items, Brush color, int max)
        {
            List<string> list = items.ToList();
            StackPanel s = new StackPanel();
            s.Margin = new Thickness(0, 10, 0, 0);
            for (int i = 0; i < list.Count && i < max; i++)
            {
                TextBlock t = T.Txt("•  " + list[i], 12.5, FontWeights.Normal, color);
                t.TextWrapping = TextWrapping.Wrap;
                t.TextTrimming = TextTrimming.None;
                t.Margin = new Thickness(0, 2, 0, 0);
                s.Children.Add(t);
            }
            if (list.Count > max) s.Children.Add(T.Txt("…e altri " + (list.Count - max) + " (vedi log)", 12, FontWeights.Normal, T.Muted));
            bannerBody.Children.Add(s);
        }

        private void AddBannerButtons(params FlatButton[] buttons)
        {
            WrapPanel w = new WrapPanel();
            w.Margin = new Thickness(0, 14, 0, 0);
            foreach (FlatButton b in buttons) { b.Margin = new Thickness(0, 0, 8, 0); b.Padding = new Thickness(14, 8, 14, 8); w.Children.Add(b); }
            bannerBody.Children.Add(w);
        }

        private FlatButton GoldButton(string text) { return new FlatButton(text, T.GoldGrad(), T.B("#15110A"), T.B("#E9C46A"), null); }
        private FlatButton GhostButton(string text) { return new FlatButton(text, Brushes.Transparent, T.Text, T.CardHi, T.Stroke); }

        private void ShowIdleBanner()
        {
            SetBanner(T.Card, T.Stroke, T.Gold, "Pronto", "Stagione " + SeasonLabel(seasonKey),
                      "Scegli cosa fare a sinistra e premi Avvia. Alla fine qui trovi l'esito: se la stagione è stata caricata sul sito oppure no, e perché.");
            FlatButton site = GhostButton("Apri il sito");
            site.Click += delegate { OpenUrl(SiteUrl); };
            FlatButton cp = GhostButton("Control panel");
            cp.Click += delegate { OpenUrl(SiteUrl + "control.html"); };
            AddBannerButtons(site, cp);
        }

        private void ShowRunningBanner(string mode)
        {
            SetBanner(T.Card, T.GoldDim, T.Gold, "In corso",
                      mode == "upload" ? "Caricamento su Firebase…" : "Scraping della stagione " + SeasonLabel(seasonKey) + "…",
                      mode == "local" ? "Modalità solo locale: alla fine niente verrà caricato." : "Puoi lasciare la finestra in background: ti avviso con una notifica quando finisce.");
        }

        private void ShowBlockedBanner()
        {
            SetBanner(T.WarnBg, T.B("#5C4210"), T.Warn, "Non caricata",
                      "La stagione " + string.Join(", ", notUploaded.Select(SeasonLabel).ToArray()) + " NON è stata caricata",
                      "Il sito mostra ancora i dati di prima. " + (qualityIssues.Count > 0
                          ? "Il caricamento è stato bloccato dai controlli di qualità:"
                          : "Il caricamento su Firebase non è riuscito: guarda il log."));
            if (qualityIssues.Count > 0) AddBannerList(qualityIssues, T.Text, 5);
            FlatButton fix = GhostButton("Apri file dati");
            fix.Click += delegate { OpenPath(System.IO.Path.Combine(root, "data", "data_" + seasonKey + ".json"), true); };
            FlatButton log = GhostButton("Vedi log");
            log.Click += delegate { ShowTab(1); };
            FlatButton force = GoldButton("Carica comunque");
            force.Click += delegate {
                MessageBoxResult r = MessageBox.Show(this,
                    "Caricare i file del PC su Firebase così come sono?\n\nI problemi elencati finiranno online. Correggili prima, se puoi.",
                    "Carica comunque", MessageBoxButton.YesNo, MessageBoxImage.Warning);
                if (r == MessageBoxResult.Yes) StartRun("upload", false);
            };
            AddBannerButtons(force, fix, log);
            ShowTab(1);
        }

        private void ShowLocalBanner()
        {
            SetBanner(T.InfoBg, T.B("#1E3A5F"), T.Info, "Solo locale", "Dati salvati sul PC, niente caricato",
                      "Il sito non cambia finché non carichi. " + (qualityIssues.Count > 0 ? "Attenzione, ci sono problemi di qualità:" : "I controlli di qualità sono passati."));
            if (qualityIssues.Count > 0) AddBannerList(qualityIssues, T.Text, 5);
            FlatButton up = GoldButton("Carica ora su Firebase");
            up.Click += delegate { StartRun("upload", false); };
            FlatButton file = GhostButton("Apri file dati");
            file.Click += delegate { OpenPath(System.IO.Path.Combine(root, "data", "data_" + seasonKey + ".json"), true); };
            AddBannerButtons(up, file);
        }

        private void ShowSuccessBanner()
        {
            bool any = uploadedSeasons.Count > 0;
            SetBanner(T.OkBg, T.B("#1F4A2C"), T.Ok, any ? "Caricata" : "Già aggiornata",
                      any ? "Stagione " + string.Join(", ", uploadedSeasons.Select(SeasonLabel).ToArray()) + " caricata su Firebase"
                          : "Nessuna modifica da caricare",
                      any ? "Il sito mostra i dati nuovi (ricarica la pagina se l'avevi aperta)." : "I dati sul PC erano identici a quelli su Firebase.");
            if (failedAwards.Count > 0)
                AddBannerList(new[] { "Premi con errori di scraping (gli altri sono stati caricati): " + string.Join(", ", failedAwards.ToArray()) }, T.Warn, 1);
            FlatButton site = GoldButton("Apri il sito");
            site.Click += delegate { OpenUrl(SiteUrl); };
            FlatButton cp = GhostButton("Control panel");
            cp.Click += delegate { OpenUrl(SiteUrl + "control.html"); };
            AddBannerButtons(site, cp);
        }

        private void ShowCrashBanner(int exitCode)
        {
            SetBanner(T.ErrBg, T.B("#5A2328"), T.Err, "Errore",
                      "Lo scraper si è fermato prima della fine",
                      "Niente è stato caricato su Firebase" + (exitCode > 0 ? " (codice di uscita " + exitCode + ")" : "") + ". Ultime righe di errore:");
            if (stderrTail.Count > 0) AddBannerList(stderrTail.Skip(Math.Max(0, stderrTail.Count - 4)), T.Err, 4);
            FlatButton log = GhostButton("Vedi log completo");
            log.Click += delegate { ShowTab(1); };
            FlatButton again = GoldButton("Riprova");
            again.Click += delegate { StartRun(runMode, false); };
            AddBannerButtons(again, log);
            ShowTab(1);
        }

        // ---------------------------------------------------------------- NOTIFY
        [StructLayout(LayoutKind.Sequential)]
        private struct FLASHWINFO { public uint cbSize; public IntPtr hwnd; public uint dwFlags; public uint uCount; public uint dwTimeout; }
        [DllImport("user32.dll")]
        private static extern bool FlashWindowEx(ref FLASHWINFO pwfi);

        private void Notify(string title, string text, System.Windows.Forms.ToolTipIcon icon, bool good)
        {
            if (previewMode) return;
            try { if (good) SystemSounds.Asterisk.Play(); else SystemSounds.Exclamation.Play(); } catch { }
            try
            {
                if (!IsActive)
                {
                    FLASHWINFO f = new FLASHWINFO();
                    f.cbSize = (uint)Marshal.SizeOf(typeof(FLASHWINFO));
                    f.hwnd = new WindowInteropHelper(this).Handle;
                    f.dwFlags = 3 | 12;   // caption + taskbar, until the window comes to the front
                    FlashWindowEx(ref f);
                }
            }
            catch { }
            try
            {
                if (tray == null)
                {
                    tray = new System.Windows.Forms.NotifyIcon();
                    string ico = System.IO.Path.Combine(root, "favicon.ico");
                    tray.Icon = File.Exists(ico) ? new System.Drawing.Icon(ico) : System.Drawing.SystemIcons.Application;
                    tray.Text = "Season Awards Scraper";
                    tray.BalloonTipClicked += delegate { Activate(); WindowState = WindowState.Normal; };
                }
                tray.Visible = true;
                tray.ShowBalloonTip(10000, title, text.Length > 240 ? text.Substring(0, 237) + "…" : text, icon);
            }
            catch { }
        }

        // ---------------------------------------------------------------- SUMMARY
        private void LoadSummary()
        {
            summaryGrid.Children.Clear();
            summaryGrid.RowDefinitions.Clear();
            summaryGrid.ColumnDefinitions.Clear();
            string path = System.IO.Path.Combine(root, "data", "analysis.json");
            if (!File.Exists(path)) { summaryNote.Text = "data/analysis.json non trovato."; return; }

            Dictionary<string, object> analysis;
            try
            {
                JavaScriptSerializer js = new JavaScriptSerializer();
                js.MaxJsonLength = int.MaxValue;
                analysis = js.DeserializeObject(File.ReadAllText(path)) as Dictionary<string, object>;
            }
            catch (Exception ex) { summaryNote.Text = "analysis.json illeggibile: " + ex.Message; return; }

            Dictionary<string, object> years = D(analysis, "years");
            Dictionary<string, object> season = D(years, seasonKey);
            summaryNote.Text = "Nomination trovate / attese per la stagione " + SeasonLabel(seasonKey) +
                               "   ·   aggiornato " + FormatStamp(S(analysis, "generated"));

            summaryGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(150) });
            for (int i = 0; i < 4; i++) summaryGrid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            string[] heads = { "PREMIO", "FILM", "REGIA", "ATTORI", "ATTRICI" };
            AddRow();
            for (int c = 0; c < heads.Length; c++) Cell(0, c, T.Txt(heads[c], 10.5, FontWeights.Bold, T.Muted), c == 0);

            string[] cats = { "best-film", "best-director", "best-actor", "best-actress" };
            int row = 1;
            foreach (string code in Awards)
            {
                AddRow();
                Dictionary<string, object> aw = D(season, code);
                Cell(row, 0, T.Txt(Names[code], 13, FontWeights.SemiBold, T.Text), true);
                bool combined = code == "gotham" || code == "bifa" || code == "lafca" || (code == "spirit" && seasonEnd >= 2023);
                for (int c = 0; c < 4; c++)
                {
                    if (combined && c == 3) continue;
                    Dictionary<string, object> cell = D(aw, cats[c]);
                    UIElement el;
                    if (combined && c == 2)
                    {
                        int a = N(D(aw, "best-actor"), "nominations"), b = N(D(aw, "best-actress"), "nominations");
                        el = Pill(a + b == 0 ? "–" : a + " + " + b, a + b == 0 ? "pending" : "info");
                        Border wrap = (Border)el;
                        Grid.SetColumnSpan(wrap, 2);
                    }
                    else
                    {
                        int noms = N(cell, "nominations"), exp = N(cell, "expected");
                        string status = S(cell, "status");
                        if (cell == null || (noms == 0 && exp == 0)) el = Pill("—", "na");
                        else if (exp == 0) el = Pill(noms.ToString(), status);   // no expected count (AFI, NBR films)
                        else el = Pill(noms + " / " + exp, status);
                    }
                    Cell(row, c + 1, el, false);
                }
                row++;
            }
        }

        private void AddRow() { summaryGrid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(34) }); }

        private void Cell(int row, int col, UIElement el, bool left)
        {
            FrameworkElement fe = el as FrameworkElement;
            if (fe != null)
            {
                fe.VerticalAlignment = VerticalAlignment.Center;
                fe.HorizontalAlignment = left ? HorizontalAlignment.Left : HorizontalAlignment.Center;
            }
            Grid.SetRow(el, row);
            Grid.SetColumn(el, col);
            summaryGrid.Children.Add(el);
        }

        private Border Pill(string text, string status)
        {
            Brush fg = T.Muted, bg = Brushes.Transparent;
            if (status == "ok") { fg = T.Ok; bg = T.OkBg; }
            else if (status == "error") { fg = T.Err; bg = T.ErrBg; }
            else if (status == "pending") { fg = T.Warn; bg = T.WarnBg; }
            else if (status == "info") { fg = T.GoldHi; bg = T.GoldDim; }
            else if (status == "na") { fg = T.Faint; }
            Border b = new Border();
            b.Background = bg;
            b.CornerRadius = new CornerRadius(999);
            b.Padding = new Thickness(10, 2, 10, 3);
            TextBlock t = T.Txt(text, 12, FontWeights.SemiBold, fg);
            t.TextTrimming = TextTrimming.None;
            b.Child = t;
            return b;
        }

        // ---------------------------------------------------------------- LOG
        private void AppendLog(string line, Brush color)
        {
            Run r = new Run(line + "\n");
            r.Foreground = color;
            logPara.Inlines.Add(r);
            if (logPara.Inlines.Count > 4000) logPara.Inlines.Remove(logPara.Inlines.FirstInline);
            logBox.ScrollToEnd();
            if (logFile != null) { try { logFile.WriteLine(line); } catch { } }
        }

        private void OpenLogFile(string mode)
        {
            try
            {
                string dir = System.IO.Path.Combine(root, "logs");
                Directory.CreateDirectory(dir);
                logPath = System.IO.Path.Combine(dir, "scrape_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + "_" + mode + ".log");
                logFile = new StreamWriter(logPath, false, new UTF8Encoding(false));
                logFile.AutoFlush = true;
            }
            catch { logFile = null; }
        }

        private void CloseLogFile()
        {
            if (logFile != null) { try { logFile.Dispose(); } catch { } logFile = null; }
        }

        private void CopyLog()
        {
            try
            {
                TextRange range = new TextRange(logBox.Document.ContentStart, logBox.Document.ContentEnd);
                Clipboard.SetText(range.Text);
            }
            catch { }
        }

        // ---------------------------------------------------------------- HELPERS
        private void Advance()
        {
            stepsDone = Math.Min(stepsDone + 1, stepsTotal);
            SetProgress(stepsTotal == 0 ? 0 : (double)stepsDone / stepsTotal);
        }

        private void SetProgress(double p)
        {
            p = Math.Max(0, Math.Min(1, p));
            progFill.Width = new GridLength(p, GridUnitType.Star);
            progRest.Width = new GridLength(1 - p, GridUnitType.Star);
            pctText.Text = Math.Round(p * 100) + "%";
        }

        private void UpdateElapsed()
        {
            if (startedAt == DateTime.MinValue) { elapsedText.Text = ""; return; }
            TimeSpan t = DateTime.Now - startedAt;
            elapsedText.Text = ((int)t.TotalMinutes).ToString("00") + ":" + t.Seconds.ToString("00");
        }

        private static string Counts(int film, int dir, int act)
        {
            List<string> parts = new List<string>();
            if (film > 0) parts.Add(film + (film == 1 ? " film" : " film"));
            if (dir > 0) parts.Add(dir + (dir == 1 ? " regista" : " registi"));
            if (act > 0) parts.Add(act + (act == 1 ? " interprete" : " interpreti"));
            return string.Join(" · ", parts.ToArray());
        }

        private static string SeasonLabel(string key)
        {
            string[] p = (key ?? "").Split('_');
            return p.Length == 2 && p[1].Length == 4 ? p[0] + "/" + p[1].Substring(2) : key;
        }

        private static string FormatStamp(string iso)
        {
            DateTime d;
            if (DateTime.TryParse(iso, out d)) return d.ToString("d MMM yyyy, HH:mm", new System.Globalization.CultureInfo("it-IT"));
            return iso;
        }

        private static string S(Dictionary<string, object> d, string k)
        {
            return d != null && d.ContainsKey(k) && d[k] != null ? Convert.ToString(d[k]) : "";
        }

        private static int N(Dictionary<string, object> d, string k)
        {
            if (d == null || !d.ContainsKey(k) || d[k] == null) return 0;
            try { return Convert.ToInt32(d[k]); } catch { return 0; }
        }

        private static Dictionary<string, object> D(Dictionary<string, object> d, string k)
        {
            return d != null && d.ContainsKey(k) ? d[k] as Dictionary<string, object> : null;
        }

        private void OpenUrl(string url)
        {
            try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } catch { }
        }

        private void OpenPath(string path, bool select)
        {
            try
            {
                if (select && File.Exists(path)) Process.Start("explorer.exe", "/select,\"" + path + "\"");
                else { Directory.CreateDirectory(path); Process.Start("explorer.exe", "\"" + path + "\""); }
            }
            catch { }
        }

        private void OnClosing(object sender, System.ComponentModel.CancelEventArgs e)
        {
            if (running && !previewMode)
            {
                MessageBoxResult r = MessageBox.Show(this, "Lo scraper è ancora in esecuzione. Chiudere e interromperlo?",
                    "Season Awards Scraper", MessageBoxButton.YesNo, MessageBoxImage.Question);
                if (r != MessageBoxResult.Yes) { e.Cancel = true; return; }
                try { if (proc != null && !proc.HasExited) proc.Kill(); } catch { }
            }
            CloseLogFile();
            if (tray != null) { tray.Visible = false; tray.Dispose(); }
        }

        // ---------------------------------------------------------------- PREVIEW (dev aid)
        private bool previewMode;

        public void PreparePreview(string outPath, string state)
        {
            previewMode = true;
            WindowStartupLocation = WindowStartupLocation.Manual;
            Left = -30000;
            Top = -30000;
            ShowInTaskbar = false;
            ContentRendered += delegate {
                Dispatcher.BeginInvoke(new Action(delegate {
                    Simulate(state);
                    Dispatcher.BeginInvoke(new Action(delegate {
                        rootBorder.UpdateLayout();
                        int w = (int)ActualWidth, h = (int)ActualHeight;
                        RenderTargetBitmap bmp = new RenderTargetBitmap(w, h, 96, 96, PixelFormats.Pbgra32);
                        bmp.Render(this);
                        PngBitmapEncoder enc = new PngBitmapEncoder();
                        enc.Frames.Add(BitmapFrame.Create(bmp));
                        using (FileStream fs = File.Create(outPath)) enc.Save(fs);
                        Application.Current.Shutdown();
                    }), DispatcherPriority.ApplicationIdle);
                }), DispatcherPriority.ApplicationIdle);
            };
        }

        private void Simulate(string state)
        {
            if (state == "idle") return;
            running = true;
            runMode = state == "local" ? "local" : "full";
            stepsTotal = Awards.Length + 3;
            startedAt = DateTime.Now.AddSeconds(-97);
            UpdateElapsed();
            runBtn.Enabled = false; stopBtn.Enabled = true;
            foreach (FlatButton b in modeButtons) b.Enabled = false;
            ShowRunningBanner(runMode);
            HandleEvent("{\"type\":\"start_pipeline\"}");
            string[] done = state == "running" ? Awards.Take(9).ToArray() : Awards;
            foreach (string a in done)
            {
                HandleEvent("{\"type\":\"award_start\",\"award\":\"" + a + "\"}");
                if (a == "oscar" || a == "sag" || a == "bafta" || a == "dga" || a == "pga" || a == "wga" || a == "adg" || a == "annie" || a == "critics" || a == "gg")
                    HandleEvent("{\"type\":\"award_finish\",\"award\":\"" + a + "\",\"success\":true,\"stats\":{}}");
                else if (a == "cannes")
                    HandleEvent("{\"type\":\"award_finish\",\"award\":\"cannes\",\"success\":false,\"error\":\"Year not mapped\"}");
                else
                    HandleEvent("{\"type\":\"award_finish\",\"award\":\"" + a + "\",\"success\":true,\"stats\":{\"best-film\":10,\"best-director\":1,\"best-actor\":3,\"best-actress\":2}}");
            }
            if (state == "running")
            {
                HandleEvent("{\"type\":\"award_start\",\"award\":\"astra\"}");
                AppendLog("  ASTRA (2027): https://en.wikipedia.org/wiki/...", T.Muted);
                return;
            }
            if (state == "blocked" || state == "local")
                HandleEvent("{\"type\":\"quality_issues\",\"year\":2027,\"issues\":[\"best-actor: gender of 'Moon Choi' unknown (TMDB unreachable?) \\u2014 add it to KNOWN_GENDER in scraper/scrapers/__init__.py\"]}");
            HandleEvent("{\"type\":\"award_start\",\"award\":\"gen_analysis\"}");
            HandleEvent("{\"type\":\"award_finish\",\"award\":\"gen_analysis\",\"success\":true}");
            HandleEvent("{\"type\":\"tmdb_start\"}");
            HandleEvent("{\"type\":\"tmdb_finish\",\"total_updated\":3}");
            if (state == "crash")
            {
                stderrTail.Add("Traceback (most recent call last):");
                stderrTail.Add("  File \"scraper/scrape_and_upload.py\", line 1310, in <module>");
                stderrTail.Add("requests.exceptions.ConnectionError: Max retries exceeded");
                OnProcessExit(1);
                return;
            }
            if (state == "local") { HandleEvent("{\"type\":\"upload_skipped\",\"reason\":\"--local-only\"}"); HandleEvent("{\"type\":\"pipeline_finish\",\"not_uploaded\":[],\"mode\":\"local-only\"}"); }
            else
            {
                HandleEvent("{\"type\":\"upload_start\"}");
                if (state == "blocked")
                {
                    HandleEvent("{\"type\":\"upload_blocked\",\"years\":[\"" + seasonKey + "\"]}");
                    HandleEvent("{\"type\":\"pipeline_finish\",\"not_uploaded\":[\"" + seasonKey + "\"],\"mode\":\"full\"}");
                }
                else
                {
                    HandleEvent("{\"type\":\"upload_year\",\"year_key\":\"" + seasonKey + "\",\"status\":\"uploaded\",\"entries\":126}");
                    HandleEvent("{\"type\":\"pipeline_finish\",\"not_uploaded\":[],\"mode\":\"full\"}");
                }
            }
            running = false; clock.Stop();
            runBtn.Enabled = true; stopBtn.Enabled = false;
            foreach (FlatButton b in modeButtons) b.Enabled = true;
        }
    }
}
