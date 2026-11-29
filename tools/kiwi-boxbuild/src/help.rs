// Copyright (c) 2026 SUSE Software Solutions Germany GmbH.  All rights reserved.
//
// This file is part of kiwi.
//
// kiwi is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// kiwi is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with kiwi.  If not, see <http://www.gnu.org/licenses/>
//
//! Help and error output in the layout of kiwi-ng
//!
//! kiwi-ng uses typer, which shows the options of a command in
//! panels, one per group of options, and usage errors in an error
//! panel. The command line of kiwi-boxbuild is parsed by clap, its
//! help and errors are rendered here in the same layout from the
//! definition of the clap command.
use std::ffi::OsString;
use std::io::{self, IsTerminal, Write};

use clap::error::ErrorKind;
use clap::{Arg, Command};

// Styles of the typer help, see typer.rich_utils
const STYLE_OPTION: &str = "1;36";
const STYLE_SWITCH: &str = "1;32";
const STYLE_METAVAR: &str = "1;33";
const STYLE_USAGE: &str = "33";
const STYLE_USAGE_COMMAND: &str = "1";
const STYLE_DIM: &str = "2";
const STYLE_ERROR_BORDER: &str = "31";

// Width of the output if it is not a terminal, as used by rich
const DEFAULT_WIDTH: usize = 80;

// Minimum width of the help text column of a panel
const MIN_HELP_WIDTH: usize = 20;

/// Options of the output: the width in characters and whether
/// terminal colors are used
#[derive(Debug, Clone, Copy)]
pub struct Output {
    pub width: usize,
    pub color: bool,
}

impl Output {
    pub fn for_stream(is_terminal: bool, fd: i32) -> Output {
        /*!
        Provide the output options for a stream, see width() and
        use_color()
        !*/
        Output {
            width: width(is_terminal, fd),
            color: use_color(is_terminal),
        }
    }

    fn style(&self, style: &str, text: &str) -> String {
        if self.color && ! style.is_empty() && ! text.is_empty() {
            format!("\x1b[{style}m{text}\x1b[0m")
        } else {
            text.to_string()
        }
    }
}

pub fn exit_on_parse_error(error: clap::Error, command: Command, args: &[OsString]) -> ! {
    /*!
    Show the help or the error clap reports on parsing the given
    command line in the layout of kiwi-ng, and exit

    The help of the kiwi subcommand is shown if it is requested
    after the subcommand. The version is shown as clap does
    !*/
    match error.kind() {
        ErrorKind::DisplayHelp => {
            let command = help_command(command, args);
            let output = Output::for_stream(io::stdout().is_terminal(), 1);
            let mut stdout = io::stdout();
            let _ = stdout.write_all(render_help(&command, output).as_bytes());
            let _ = stdout.flush();
            std::process::exit(0)
        },
        ErrorKind::DisplayVersion => error.exit(),
        _ => exit_with_error(&error, command)
    }
}

pub fn exit_with_error(error: &clap::Error, mut command: Command) -> ! {
    /*!
    Show the given usage error in the layout of kiwi-ng and exit
    with the exit code of clap for it
    !*/
    command.build();
    let output = Output::for_stream(io::stderr().is_terminal(), 2);
    let mut stderr = io::stderr();
    let _ = stderr.write_all(
        render_error(&command, &error_message(error), output).as_bytes()
    );
    let _ = stderr.flush();
    std::process::exit(error.exit_code())
}

fn help_command(mut command: Command, args: &[OsString]) -> Command {
    /*!
    Provide the command the help is requested for: the subcommand
    given in front of the help option, otherwise the command
    !*/
    command.build();
    let help_index = args.iter().skip(1)
        .position(|arg| arg == "--help" || arg == "-h")
        .map(|index| index + 1)
        .unwrap_or(args.len());
    let matches = command.clone()
        .ignore_errors(true)
        .try_get_matches_from(&args[..help_index]);
    let subcommand_name = matches.ok()
        .and_then(|matches| matches.subcommand_name().map(str::to_string));
    if let Some(name) = subcommand_name {
        let bin_name = command.get_bin_name()
            .unwrap_or(command.get_name()).to_string();
        if let Some(subcommand) = command.find_subcommand_mut(&name) {
            let mut subcommand = subcommand.clone()
                .bin_name(format!("{bin_name} {name}"));
            subcommand.build();
            return subcommand
        }
    }
    command
}

pub fn render_help(command: &Command, output: Output) -> String {
    /*!
    Render the help of the given built command like typer does:
    the usage, the description, a panel for the arguments, one for
    each group of options and one for the subcommands, followed by
    the text after the help
    !*/
    let mut text = String::from("\n");
    text.push_str(&usage_line(command, output));
    text.push('\n');

    let about = command.get_long_about().or(command.get_about())
        .map(|about| about.to_string())
        .unwrap_or_default();
    if ! about.trim().is_empty() {
        text.push('\n');
        // the first line is the summary, the rest is shown dim
        for (index, line) in about.trim_end().lines().enumerate() {
            let style = if index == 0 { "" } else { STYLE_DIM };
            for wrapped in wrap(line, output.width.saturating_sub(2)) {
                text.push_str(&indented(&output.style(style, &wrapped)));
            }
        }
    }
    text.push('\n');

    let arguments: Vec<Vec<Cell>> = command.get_positionals()
        .filter(|arg| ! arg.is_hide_set())
        .map(|arg| vec![
            Cell::new(positional_name(arg), STYLE_OPTION),
            Cell::new(help_text(arg), "")
        ])
        .collect();
    if ! arguments.is_empty() {
        text.push_str(&panel("Arguments", &arguments, STYLE_DIM, output));
    }
    for (title, args) in option_groups(command) {
        let rows: Vec<Vec<Cell>> = args.iter()
            .map(|arg| option_row(arg))
            .collect();
        text.push_str(&panel(&title, &rows, STYLE_DIM, output));
    }
    let commands: Vec<Vec<Cell>> = command.get_subcommands()
        .filter(|subcommand| ! subcommand.is_hide_set())
        .map(|subcommand| vec![
            Cell::new(subcommand.get_name().to_string(), STYLE_OPTION),
            Cell::new(
                subcommand.get_about()
                    .map(|about| about.to_string())
                    .unwrap_or_default(),
                ""
            )
        ])
        .collect();
    if ! commands.is_empty() {
        text.push_str(&panel("Commands", &commands, STYLE_DIM, output));
    }

    let after_help = command.get_after_long_help().or(command.get_after_help())
        .map(|after_help| after_help.to_string())
        .unwrap_or_default();
    if ! after_help.trim().is_empty() {
        text.push('\n');
        for line in after_help.trim_end().lines() {
            for wrapped in wrap(line, output.width.saturating_sub(2)) {
                text.push_str(&indented(&wrapped));
            }
        }
    }
    text
}

pub fn render_error(command: &Command, message: &str, output: Output) -> String {
    /*!
    Render the given usage error like typer does: the usage, a
    hint to the help, and the message in a red panel
    !*/
    let bin_name = command.get_bin_name().unwrap_or(command.get_name());
    let mut text = usage_line(command, output);
    text.push('\n');
    text.push_str(&format!(
        " {}\n", output.style(STYLE_DIM, &format!("Try '{bin_name} --help' for help."))
    ));
    let rows: Vec<Vec<Cell>> = vec![vec![Cell::new(message.to_string(), "")]];
    text.push_str(&panel("Error", &rows, STYLE_ERROR_BORDER, output));
    text
}

pub fn error_message(error: &clap::Error) -> String {
    /*!
    Provide the message of the given clap error without the error
    prefix, the usage and the hint to the help, which are part of
    the error panel
    !*/
    let rendered = error.to_string();
    let mut lines: Vec<&str> = rendered.lines()
        .take_while(|line| ! line.starts_with("Usage:"))
        .collect();
    while lines.last().is_some_and(|line| line.trim().is_empty()) {
        lines.pop();
    }
    let message = lines.join("\n");
    message.strip_prefix("error: ").unwrap_or(&message).to_string()
}

fn usage_line(command: &Command, output: Output) -> String {
    /*!
    The usage as shown by typer, e.g
    'Usage: kiwi-boxbuild [OPTIONS] kiwi [BUILD_OPTIONS]...'
    !*/
    let bin_name = command.get_bin_name().unwrap_or(command.get_name());
    let mut usage = Vec::new();
    if command.get_arguments().any(|arg| ! arg.is_positional() && ! arg.is_hide_set()) {
        usage.push("[OPTIONS]".to_string());
    }
    for arg in command.get_positionals().filter(|arg| ! arg.is_hide_set()) {
        usage.push(positional_usage(arg));
    }
    for subcommand in command.get_subcommands().filter(|sub| ! sub.is_hide_set()) {
        usage.push(subcommand.get_name().to_string());
        for arg in subcommand.get_positionals().filter(|arg| ! arg.is_hide_set()) {
            usage.push(positional_usage(arg));
        }
    }
    format!(
        " {} {} {}",
        output.style(STYLE_USAGE, "Usage:"),
        output.style(STYLE_USAGE_COMMAND, bin_name),
        usage.join(" ")
    ).trim_end().to_string()
}

fn option_groups(command: &Command) -> Vec<(String, Vec<&Arg>)> {
    /*!
    Group the options of the given command by their help heading,
    in the order the groups appear. Options without a heading,
    like --help and --version, belong to the Options group
    !*/
    let mut groups: Vec<(String, Vec<&Arg>)> = Vec::new();
    for arg in command.get_arguments() {
        if arg.is_positional() || arg.is_hide_set() {
            continue
        }
        let title = arg.get_help_heading().unwrap_or("Options").to_string();
        match groups.iter_mut().find(|(group, _)| *group == title) {
            Some((_, args)) => args.push(arg),
            None => groups.push((title, vec![arg]))
        }
    }
    groups
}

fn option_row(arg: &Arg) -> Vec<Cell> {
    /*!
    The columns of an option in its panel: the long name, the short
    name, the value and the help text, with the default value
    !*/
    let long = arg.get_long().map(|long| format!("--{long}")).unwrap_or_default();
    let short = arg.get_short().map(|short| format!("-{short}")).unwrap_or_default();
    let metavar = if arg.get_action().takes_values() {
        arg.get_value_names()
            .map(|names| {
                names.iter()
                    .map(|name| format!("<{}>", name.to_lowercase()))
                    .collect::<Vec<String>>()
                    .join(" ")
            })
            .unwrap_or_else(|| format!("<{}>", arg.get_id().as_str()))
    } else {
        String::new()
    };
    // the default value is shown below the help text, as typer does
    let mut help = Cell::new(help_text(arg), "");
    let defaults: Vec<String> = arg.get_default_values().iter()
        .map(|value| value.to_string_lossy().into_owned())
        .collect();
    if ! defaults.is_empty() && arg.get_action().takes_values() {
        help.push(format!("[default: {}]", defaults.join(", ")), STYLE_DIM);
    }
    vec![
        Cell::new(long, STYLE_OPTION),
        Cell::new(short, STYLE_SWITCH),
        Cell::new(metavar, STYLE_METAVAR),
        help,
    ]
}

fn help_text(arg: &Arg) -> String {
    /*!
    The help text of the given argument, with the wording of typer
    for the help and the version option
    !*/
    match arg.get_id().as_str() {
        "help" => "Show this message and exit.".to_string(),
        "version" => "Show the version and exit.".to_string(),
        _ => arg.get_long_help().or(arg.get_help())
            .map(|help| help.to_string())
            .unwrap_or_default()
    }
}

fn positional_name(arg: &Arg) -> String {
    /*!
    Name of a positional argument, followed by ... if it takes
    more than one value
    !*/
    let name = arg.get_value_names()
        .and_then(|names| names.first().map(|name| name.to_string()))
        .unwrap_or_else(|| arg.get_id().as_str().to_uppercase());
    if takes_many(arg) { format!("{name}...") } else { name }
}

fn positional_usage(arg: &Arg) -> String {
    /*!
    Usage of an optional positional argument, e.g [BUILD_OPTIONS]...
    !*/
    let name = positional_name(arg);
    match name.strip_suffix("...") {
        Some(name) => format!("[{name}]..."),
        None => format!("[{name}]")
    }
}

fn takes_many(arg: &Arg) -> bool {
    arg.get_num_args().is_some_and(|num| num.max_values() > 1)
}

/// A cell of a panel row: texts in their styles, each starting
/// on a new line, e.g the help of an option and its default value
#[derive(Debug)]
struct Cell {
    parts: Vec<(String, &'static str)>,
}

impl Cell {
    fn new(text: String, style: &'static str) -> Cell {
        Cell { parts: vec![(text, style)] }
    }

    fn push(&mut self, text: String, style: &'static str) {
        self.parts.push((text, style));
    }

    fn is_empty(&self) -> bool {
        self.parts.iter().all(|(text, _)| text.is_empty())
    }

    fn width(&self) -> usize {
        self.parts.iter()
            .flat_map(|(text, _)| text.lines())
            .map(char_width)
            .max()
            .unwrap_or(0)
    }

    fn lines(&self, width: usize) -> Vec<(String, &'static str)> {
        /*!
        The lines of the cell wrapped to the given width, each with
        its style
        !*/
        self.parts.iter()
            .filter(|(text, _)| ! text.is_empty())
            .flat_map(|(text, style)| {
                text.lines()
                    .flat_map(move |line| wrap(line, width))
                    .map(move |line| (line, *style))
            })
            .collect()
    }
}

fn panel(title: &str, rows: &[Vec<Cell>], border_style: &str, output: Output) -> String {
    /*!
    Render the given rows as panel with the given title, like the
    panels of typer, which are rich tables without borders in a
    box with rounded corners. The columns are separated by two
    spaces, empty columns are left out and the last column takes
    the remaining width, its text is wrapped
    !*/
    let columns = rows.iter().map(|row| row.len()).max().unwrap_or(0);
    let used: Vec<usize> = (0..columns)
        .filter(|column| {
            rows.iter().any(|row| row.get(*column).is_some_and(|cell| ! cell.is_empty()))
        })
        .collect();
    let inner_width = output.width.saturating_sub(4).max(MIN_HELP_WIDTH);
    let mut widths: Vec<usize> = used.iter()
        .map(|column| {
            rows.iter()
                .filter_map(|row| row.get(*column))
                .map(Cell::width)
                .max()
                .unwrap_or(0)
        })
        .collect();
    // the last column takes the width the other columns leave
    if let Some((last, others)) = widths.split_last_mut() {
        let others_width = others.iter().sum::<usize>() + 2 * others.len();
        *last = inner_width.saturating_sub(others_width).max(MIN_HELP_WIDTH);
    }
    let table_width = widths.iter().sum::<usize>() + 2 * widths.len().saturating_sub(1);
    let inner_width = inner_width.max(table_width);

    let border = |text: &str| output.style(border_style, text);
    let title_width = char_width(title);
    let mut text = format!(
        "{}{}{}\n",
        border("╭─ "),
        border(title),
        border(&format!(" {}╮", "─".repeat(inner_width.saturating_sub(title_width + 1))))
    );
    for row in rows {
        let cell_lines: Vec<Vec<(String, &'static str)>> = used.iter()
            .zip(&widths)
            .map(|(column, width)| {
                row.get(*column).map(|cell| cell.lines(*width)).unwrap_or_default()
            })
            .collect();
        let height = cell_lines.iter().map(|lines| lines.len()).max().unwrap_or(0).max(1);
        for line_index in 0..height {
            let mut line = String::new();
            let mut line_width = 0;
            for (column_index, (lines, width)) in cell_lines.iter().zip(&widths).enumerate() {
                if column_index > 0 {
                    line.push_str("  ");
                    line_width += 2;
                }
                let (content, style) = lines.get(line_index)
                    .map(|(content, style)| (content.as_str(), *style))
                    .unwrap_or(("", ""));
                let content_width = char_width(content);
                line.push_str(&output.style(style, content));
                line.push_str(&" ".repeat(width.saturating_sub(content_width)));
                line_width += content_width.max(*width);
            }
            text.push_str(&format!(
                "{} {}{} {}\n",
                border("│"),
                line,
                " ".repeat(inner_width.saturating_sub(line_width)),
                border("│")
            ));
        }
    }
    text.push_str(&format!(
        "{}\n",
        border(&format!("╰{}╯", "─".repeat(inner_width + 2)))
    ));
    text
}

fn indented(line: &str) -> String {
    /*!
    A line of text indented by one space like typer does, an empty
    line stays empty
    !*/
    if line.is_empty() { "\n".to_string() } else { format!(" {line}\n") }
}

fn char_width(text: &str) -> usize {
    text.chars().count()
}

pub fn wrap(text: &str, width: usize) -> Vec<String> {
    /*!
    Wrap the given line of text at word boundaries to lines of the
    given width. The indentation of the line is kept, words longer
    than the width are split
    !*/
    let width = width.max(1);
    let indent: String = text.chars().take_while(|c| *c == ' ').collect();
    if text.trim().is_empty() {
        return vec![String::new()]
    }
    let mut lines: Vec<String> = Vec::new();
    let mut line = indent.clone();
    for word in text.split_whitespace() {
        let mut word = word.to_string();
        loop {
            let separator = usize::from(char_width(&line) > char_width(&indent));
            if char_width(&line) + separator + char_width(&word) <= width {
                if separator == 1 {
                    line.push(' ');
                }
                line.push_str(&word);
                break
            }
            if char_width(&line) > char_width(&indent) {
                lines.push(std::mem::replace(&mut line, indent.clone()));
                continue
            }
            // a word longer than the line is split
            let room = width.saturating_sub(char_width(&indent)).max(1);
            let head: String = word.chars().take(room).collect();
            word = word.chars().skip(room).collect();
            line.push_str(&head);
            lines.push(std::mem::replace(&mut line, indent.clone()));
            if word.is_empty() {
                break
            }
        }
    }
    if char_width(&line) > char_width(&indent) {
        lines.push(line);
    }
    lines
}

fn use_color(is_terminal: bool) -> bool {
    /*!
    Use terminal colors for a terminal, unless NO_COLOR is set or
    the terminal is a dumb one. On Windows the console requires
    a mode for color sequences, colors are not used there
    !*/
    is_terminal
        && ! cfg!(windows)
        && std::env::var_os("NO_COLOR").map_or(true, |value| value.is_empty())
        && std::env::var("TERM").map(|term| term != "dumb").unwrap_or(true)
}

fn width(is_terminal: bool, fd: i32) -> usize {
    /*!
    Width of the output: the COLUMNS environment variable if set,
    the width of the terminal, or 80 characters, like rich does
    !*/
    if let Some(columns) = std::env::var("COLUMNS").ok()
        .and_then(|columns| columns.trim().parse::<usize>().ok())
        .filter(|columns| *columns > 0) {
        return columns
    }
    if is_terminal {
        if let Some(columns) = terminal_columns(fd) {
            return columns
        }
    }
    DEFAULT_WIDTH
}

#[cfg(target_os = "linux")]
fn terminal_columns(fd: i32) -> Option<usize> {
    /*!
    Width of the terminal of the given file descriptor, read by
    the TIOCGWINSZ ioctl
    !*/
    #[repr(C)]
    #[derive(Default)]
    struct WinSize {
        rows: u16,
        columns: u16,
        x_pixels: u16,
        y_pixels: u16,
    }
    extern "C" {
        fn ioctl(fd: std::ffi::c_int, request: std::ffi::c_ulong, ...) -> std::ffi::c_int;
    }
    #[cfg(any(
        target_arch = "powerpc", target_arch = "powerpc64",
        target_arch = "mips", target_arch = "mips64", target_arch = "sparc64"
    ))]
    const TIOCGWINSZ: std::ffi::c_ulong = 0x40087468;
    #[cfg(not(any(
        target_arch = "powerpc", target_arch = "powerpc64",
        target_arch = "mips", target_arch = "mips64", target_arch = "sparc64"
    )))]
    const TIOCGWINSZ: std::ffi::c_ulong = 0x5413;
    let mut size = WinSize::default();
    // SAFETY: TIOCGWINSZ writes a struct winsize to the given pointer
    let result = unsafe { ioctl(fd, TIOCGWINSZ, &mut size as *mut WinSize) };
    (result == 0 && size.columns > 0).then_some(usize::from(size.columns))
}

#[cfg(not(target_os = "linux"))]
fn terminal_columns(_fd: i32) -> Option<usize> {
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cli::Cli;
    use clap::CommandFactory;

    const PLAIN: Output = Output { width: 80, color: false };

    fn command() -> Command {
        let mut command = Cli::command();
        command.build();
        command
    }

    fn os_args(args: &[&str]) -> Vec<OsString> {
        args.iter().map(OsString::from).collect()
    }

    #[test]
    fn test_render_help() {
        let command = command();
        let help = render_help(&command, PLAIN);
        let lines: Vec<&str> = help.lines().collect();
        assert_eq!(lines[1], " Usage: kiwi-boxbuild [OPTIONS] kiwi [BUILD_OPTIONS]...");
        assert_eq!(lines[3], " Build an image in a self contained box");
        // a panel for each group of options in the order of the
        // definition, the commands at the end
        let titles: Vec<&str> = lines.iter()
            .filter_map(|line| line.strip_prefix("╭─ "))
            .map(|line| line.split(" ─").next().unwrap())
            .collect();
        assert_eq!(titles, ["Global options", "Boxbuild options", "Options", "Commands"]);
        // all options are shown, each with its value
        for arg in command.get_arguments().filter(|arg| ! arg.is_positional()) {
            let long = format!("--{}", arg.get_long().unwrap());
            assert!(
                lines.iter().any(|line| line.starts_with(&format!("│ {long} "))),
                "{long} missing"
            );
        }
        assert!(help.contains("│ --box               <name>  "));
        let help_line = lines.iter().find(|line| line.starts_with("│ --help ")).unwrap();
        assert_eq!(
            help_line.trim_matches(['│', ' ']).split_whitespace().collect::<Vec<&str>>(),
            ["--help", "-h", "Show", "this", "message", "and", "exit."]
        );
        assert!(help.contains("│ kiwi  Options of the kiwi-ng system build command"));
        // panels have the width of the output
        for line in lines.iter().filter(|line| line.starts_with(['╭', '│', '╰'])) {
            assert_eq!(line.chars().count(), 80, "{line:?}");
        }
        // the text after the help is shown at the end
        assert!(help.trim_end().ends_with("--description DIR --target-dir DIR"));
    }

    #[test]
    fn test_render_help_narrow() {
        // the help text column is not narrower than its minimum,
        // panels get wider than the output instead
        let help = render_help(&command(), Output { width: 30, color: false });
        assert!(help.lines().any(|line| line.starts_with("│ --box-config")));
        for line in help.lines().filter(|line| line.starts_with('│')) {
            assert!(line.ends_with('│'), "{line:?}");
        }
    }

    #[test]
    fn test_render_help_color() {
        let help = render_help(&command(), Output { width: 80, color: true });
        assert!(help.contains("\x1b[33mUsage:\x1b[0m \x1b[1mkiwi-boxbuild\x1b[0m"));
        assert!(help.contains("\x1b[1;36m--box\x1b[0m"));
        assert!(help.contains("\x1b[1;33m<name>\x1b[0m"));
        assert!(help.contains("\x1b[1;32m-h\x1b[0m"));
        assert!(help.contains("\x1b[2m╭─ \x1b[0m"));
    }

    #[test]
    fn test_render_help_default_value() {
        let mut command = Command::new("tool")
            .arg(Arg::new("cpus").long("cpus").value_name("NUMBER")
                .default_value("4").help("Number of CPUs"))
            .arg(Arg::new("memory").long("memory").value_name("SIZE")
                .default_value("8G").help("Memory size of the virtual machine \
                which is reserved for the build of the image"));
        command.build();
        let help = render_help(&command, Output { width: 60, color: false });
        // the default value is shown below the help text
        let lines: Vec<&str> = help.lines().collect();
        let cpus = lines.iter().position(|line| line.starts_with("│ --cpus ")).unwrap();
        assert!(lines[cpus].contains("<number>  Number of CPUs "), "{help}");
        assert!(lines[cpus + 1].trim_matches(['│', ' ']) == "[default: 4]", "{help}");
        assert!(lines.iter().any(|line| line.trim_matches(['│', ' ']) == "[default: 8G]"), "{help}");
    }

    #[test]
    fn test_help_command() {
        // the help of the kiwi subcommand
        for args in [
            &["kiwi-boxbuild", "kiwi", "--help"][..],
            &["kiwi-boxbuild", "--box", "leap", "kiwi", "-h"][..],
        ] {
            let command = help_command(Cli::command(), &os_args(args));
            assert_eq!(command.get_bin_name(), Some("kiwi-boxbuild kiwi"), "{args:?}");
            let help = render_help(&command, PLAIN);
            assert!(help.contains(" Usage: kiwi-boxbuild kiwi [OPTIONS] [BUILD_OPTIONS]..."));
            assert!(help.contains("╭─ Arguments "));
            assert!(help.contains("│ BUILD_OPTIONS...  Options of the kiwi-ng system build"));
        }
        // the help of kiwi-boxbuild, also for a box named kiwi
        for args in [
            &["kiwi-boxbuild", "--help"][..],
            &["kiwi-boxbuild", "--box", "kiwi", "--help"][..],
        ] {
            let command = help_command(Cli::command(), &os_args(args));
            assert_eq!(command.get_name(), "kiwi-boxbuild", "{args:?}");
        }
    }

    #[test]
    fn test_render_error() {
        let command = command();
        let error = Cli::command()
            .try_get_matches_from(["kiwi-boxbuild", "--foo"])
            .unwrap_err();
        let message = error_message(&error);
        assert_eq!(message.lines().next(), Some("unexpected argument '--foo' found"));
        assert!(! message.contains("Usage:"));
        let text = render_error(&command, &message, PLAIN);
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines[0], " Usage: kiwi-boxbuild [OPTIONS] kiwi [BUILD_OPTIONS]...");
        assert_eq!(lines[1], " Try 'kiwi-boxbuild --help' for help.");
        assert!(lines[2].starts_with("╭─ Error ─"));
        assert!(lines[3].starts_with("│ unexpected argument '--foo' found "));
        assert!(text.trim_end().ends_with('╯'));
        // the border of the error panel is red
        let text = render_error(&command, &message, Output { width: 80, color: true });
        assert!(text.contains("\x1b[31m╭─ \x1b[0m"));
    }

    #[test]
    fn test_wrap() {
        assert_eq!(wrap("one two three", 7), ["one two", "three"]);
        // the indentation is kept
        assert_eq!(wrap("  one two three", 9), ["  one two", "  three"]);
        // words longer than the line are split
        assert_eq!(wrap("abcdefghij", 4), ["abcd", "efgh", "ij"]);
        assert_eq!(wrap("", 10), [""]);
    }
}
