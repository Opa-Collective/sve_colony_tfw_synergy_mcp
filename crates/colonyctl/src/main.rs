use anyhow::Result;
use clap::{Parser, Subcommand};
use colony_core::statgate::{evaluate, StatGateRequest};
use std::{env, fs};

#[derive(Parser)]
#[command(name = "colonyctl", version, about = "SVE Colony command line")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}
#[derive(Subcommand)]
enum Cmd {
    Health {
        #[arg(long)]
        api: Option<String>,
    },
    StatGate {
        file: String,
    },
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    match cli.cmd {
        Cmd::Health { api } => {
            let api = api.unwrap_or_else(|| {
                env::var("COLONY_API_URL").unwrap_or_else(|_| "http://127.0.0.1:8080".into())
            });
            let v: reqwest::Response = reqwest::get(format!("{api}/healthz")).await?;
            println!("{}", v.text().await?);
        }
        Cmd::StatGate { file } => {
            let req: StatGateRequest = serde_json::from_str(&fs::read_to_string(file)?)?;
            println!("{}", serde_json::to_string_pretty(&evaluate(&req))?);
        }
    }
    Ok(())
}
